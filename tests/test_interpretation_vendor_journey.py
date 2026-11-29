"""Source-bound individual meaning reviews through real synthetic HTTPS and Chromium."""
from html import escape
from io import BytesIO
import importlib
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlencode, urlsplit
from zipfile import ZipFile

import pytest

from test_resumable_assessment import assessment_ctx
from test_synthetic_analyst_pilot import _Forms
from test_synthetic_vendor_journey import (
    ANALYST_SESSION, VENDOR_SESSION, _browser_login, _vendor_login, vendor_pilot,
)
from test_focused_vendor_journey import (
    _RequestForms, _assert_export, _deliver, _invite, _record_request, _saved, _seed, _sources,
)


def _captured(pilot):
    _, originals = _seed(pilot)
    _vendor_login(pilot.vendor)
    for requirement, name in (('ENC-01', 'vendor-tls-scan.txt'), ('BCP-01', 'vendor-dr-test.txt')):
        token, _ = _invite(pilot, requirement)
        _deliver(pilot, token, name, originals[name])
    return originals


def _candidate(pilot, requirement, dimension, value, *, filename=None):
    filename = filename or ('vendor-tls-scan.txt' if requirement == 'ENC-01' else 'vendor-dr-test.txt')
    return next(candidate for candidate in _saved(pilot).report['interpretation_candidates']
                if candidate['requirement_id'] == requirement and candidate['dimension'] == dimension
                and candidate['value'] == value and candidate['filename'] == filename)


def _meaning_fields(pilot, candidate):
    forms = _RequestForms(pilot.client.request('GET', '/').body).forms
    return next(dict(fields) for path, fields in forms if path == '/interpretation/review'
                and fields['fact_id'] == candidate['fact_id'])


def _review_meaning(pilot, requirement, dimension, value, decision, rationale):
    candidate = _candidate(pilot, requirement, dimension, value)
    fields = _meaning_fields(pilot, candidate)
    fields.update(decision=decision, rationale=rationale)
    if decision == 'supported':
        assert candidate['confirmation_allowed'], candidate
        fields['confirms_meaning'] = 'yes'
    result = pilot.client.request('POST', '/interpretation/review', fields=fields, follow=True)
    assert result.status == 200, result.body
    return candidate


def _review_families(pilot):
    # Ordinary and adverse interpretations are separate, as are the two challenges.
    for requirement, dimension, value, decision, reason in (
        ('ENC-01', 'enabled_version', 12, 'supported', 'The primary listener explicitly enables TLS 1.2.'),
        ('ENC-01', 'enabled_version', 11, 'supported', '<script>adverse</script> The alternate listener enables TLS 1.1.'),
        ('ENC-01', 'legacy_rejected', True, 'ambiguous', 'The quoted rejection needs endpoint coverage clarification.'),
        ('BCP-01', 'completed', True, 'supported', 'The cited source explicitly describes a completed exercise.'),
        ('BCP-01', 'achieved_rto_minutes', 210, 'supported', 'The exact quoted achieved RTO is 210 minutes.'),
        ('BCP-01', 'achieved_rpo_minutes', 45, 'unsupported', 'The achieved RPO interpretation needs independent source validation.'),
        ('BCP-01', 'scope_complete', False, 'supported', 'The quoted identity-provider exclusion is an adverse exercise scope meaning.'),
    ):
        _review_meaning(pilot, requirement, dimension, value, decision, reason)


def _assert_meanings(report, *, changed):
    records = report['interpretation_reviews']
    assert len(records) == 7
    assert {(record['requirement_id'], record['action']) for record in records} >= {
        ('ENC-01', 'meaning'), ('ENC-01', 'exception'), ('ENC-01', 'challenge'),
        ('BCP-01', 'meaning'), ('BCP-01', 'exception'), ('BCP-01', 'challenge')}
    assert {record['decision'] for record in records} == {'supported', 'unsupported', 'ambiguous'}
    assert all(record['actor']['subject'] == 'synthetic-analyst' for record in records)
    for record in records:
        expected = 'Stale context' if changed and record['requirement_id'] == 'BCP-01' else 'Current'
        assert record['status'] == expected
        source, context = record['candidate'], record['context']
        assert source['quote'] and source['location'] and len(source['content_sha256']) == 64
        assert context['policy_version'] and context['threshold'] and context['customer_policy_id']
        assert context['service'] == report['assessment_context']['service']
        assert context['environment'] and context['as_of']
        assert type(context['uncertainties']) is list and type(context['blocking_reasons']) is list
    assert all(row['outcome'] in ('Needs Review', 'Evidence Missing') for row in report['requirements'])
    assert report['risk']['residual_score'] is None and report['risk']['approved_risk'] is False
    assert report['review_completion']['vendor_approved'] is False
    assert all(not fact['confirmed'] for evaluation in report['assessment_context']['evaluations']
               for fact in evaluation['facts'])


def test_https_individual_normal_adverse_and_challenged_meanings_survive_response_and_resume(vendor_pilot):
    pilot = vendor_pilot
    originals = _captured(pilot)
    _review_families(pilot)
    before = _saved(pilot)
    _assert_meanings(before.report, changed=False)
    snapshot = json.loads(json.dumps(before.report['interpretation_reviews']))
    # A fresh form cannot convert a challenged interpretation into confirmation.
    challenged = _candidate(pilot, 'BCP-01', 'achieved_rpo_minutes', 45)
    assert challenged['confirmation_allowed'] is False and challenged['blocking_reasons']
    fields = _meaning_fields(pilot, challenged)
    fields.update(decision='supported', rationale='Attempt to bypass the prior challenge.', confirms_meaning='yes')
    assert pilot.client.request('POST', '/interpretation/review', fields=fields).status == 409
    assert _saved(pilot).revision == before.revision
    _record_request(pilot)
    question, = [request['question'] for request in _saved(pilot).report['focused_followups']]
    fields = _Forms(pilot.client.request('GET', '/').body).forms['/finish']
    assert pilot.client.request('POST', '/finish', fields=fields, follow=True).status == 200
    token, _ = _invite(pilot, 'BCP-01', focused=True)
    _deliver(pilot, token, 'vendor-dr-response.txt', originals['vendor-dr-response.txt'])
    after = _saved(pilot)
    assert after.completion_stale
    _assert_meanings(after.report, changed=True)
    assert [dict(record, status=old['status']) for record, old in zip(after.report['interpretation_reviews'], snapshot)] == snapshot
    page = pilot.client.request('GET', '/')
    assert b'&lt;script&gt;adverse&lt;/script&gt;' in page.body and b'<script>' not in page.body
    assert pilot.client.request('POST', '/finish', fields=_Forms(page.body).forms['/finish'], follow=True).status == 200
    page = pilot.client.request('GET', '/')
    old_handle = pilot.client.cookies[ANALYST_SESSION]
    assert pilot.client.request('POST', '/logout', fields=_Forms(page.body).forms['/logout'], follow=True).status == 200
    assert pilot.client.request('GET', '/download.zip').status == 401
    pilot.client.login()
    assert pilot.client.cookies[ANALYST_SESSION] != old_handle
    package = pilot.client.request('GET', '/download.zip')
    report = _assert_export(package.body, originals, question, token)
    _assert_meanings(report, changed=True)
    with ZipFile(BytesIO(package.body)) as archive:
        html = archive.read('summary.html').decode()
        assert '<script>' not in html and '&lt;script&gt;adverse&lt;/script&gt;' in html
        for review in report['interpretation_reviews']:
            assert escape(review['candidate']['quote'], quote=True) in html
            assert review['candidate']['content_sha256'] in html
            assert escape(review['context']['policy_version'], quote=True) in html
            assert escape(review['rationale'], quote=True) in html


@pytest.mark.parametrize('mutation', [
    'actor', 'source', 'value', 'assessment', 'bundle', 'fact', 'fingerprint', 'missing_confirmation',
    'blank_rationale', 'replay', 'csrf', 'origin', 'vendor', 'files', 'duplicate_decision',
])
def test_https_meaning_command_rejects_browser_authority_forgery_and_replay(vendor_pilot, mutation):
    pilot = vendor_pilot
    _captured(pilot)
    candidate = _candidate(pilot, 'ENC-01', 'enabled_version', 12)
    fields = _meaning_fields(pilot, candidate)
    fields.update(decision='supported', rationale='Confirm only the exact quoted primary TLS meaning.', confirms_meaning='yes')
    client, headers, files, body = pilot.client, {}, (), None
    if mutation in ('actor', 'source', 'value', 'assessment'):
        fields[{'actor': 'actor', 'source': 'content_sha256', 'value': 'value', 'assessment': 'assessment_id'}[mutation]] = 'forged'
    elif mutation in ('bundle', 'fact', 'fingerprint'):
        fields[{'bundle': 'bundle_fingerprint', 'fact': 'fact_id', 'fingerprint': 'fact_fingerprint'}[mutation]] = '0' * 64
    elif mutation == 'missing_confirmation':
        fields.pop('confirms_meaning')
    elif mutation == 'blank_rationale':
        fields['rationale'] = '   '
    elif mutation == 'replay':
        assert client.request('POST', '/interpretation/review', fields=dict(fields), follow=True).status == 200
    elif mutation == 'csrf':
        fields['csrf'] = 'invalid'
    elif mutation == 'origin':
        headers['Origin'] = 'https://attacker.invalid'
    elif mutation == 'vendor':
        client = pilot.vendor
    elif mutation == 'files':
        files = (('injected.txt', b'Unrelated browser evidence must not enter a meaning review.'),)
    else:
        body = urlencode(tuple(fields.items()) + (('decision', 'unsupported'),)).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    before = _saved(pilot)
    response = client.request('POST', '/interpretation/review', fields=None if body else fields,
                              files=files, headers=headers, body=body)
    assert response.status in (400, 403, 409)
    after = _saved(pilot)
    assert (after.revision, after.state_sha256) == (before.revision, before.state_sha256)
    assert after.report['interpretation_reviews'] == before.report['interpretation_reviews']


def test_https_extraction_blocker_disables_confirmation_but_preserves_source_challenge(vendor_pilot):
    pilot = vendor_pilot
    _seed(pilot)
    _vendor_login(pilot.vendor)
    content = ('TLS scan results\n'
        f'Service: {pilot.ctx.intake.service}\nEnvironment: {pilot.ctx.intake.environment}\n'
        f'Observation date: {pilot.ctx.clock[0].date()}\nTLS 1.2 is enabled.\n').encode()
    token, _ = _invite(pilot, 'ENC-01')
    _deliver(pilot, token, 'unbound-endpoint.txt', content)
    candidate = _candidate(pilot, 'ENC-01', 'enabled_version', 12, filename='unbound-endpoint.txt')
    assert not candidate['confirmation_allowed'] and candidate['blocking_reasons']
    page = pilot.client.request('GET', '/')
    assert b'<option value="supported" disabled>' in page.body
    fields = _meaning_fields(pilot, candidate)
    fields.update(decision='supported', rationale='A port identity has not been established.', confirms_meaning='yes')
    before = _saved(pilot)
    assert pilot.client.request('POST', '/interpretation/review', fields=fields).status == 409
    assert _saved(pilot).revision == before.revision
    fields.update(decision='ambiguous', rationale='The original does not identify the endpoint for this protocol claim.')
    fields.pop('confirms_meaning')
    assert pilot.client.request('POST', '/interpretation/review', fields=fields, follow=True).status == 200
    review, = _saved(pilot).report['interpretation_reviews']
    assert review['candidate']['quote'] == 'TLS 1.2 is enabled.'
    assert review['decision'] == 'ambiguous' and review['context']['blocking_reasons']


def test_chromium_two_profiles_individual_meanings_focused_response_report_and_fresh_login(vendor_pilot, tmp_path, monkeypatch):
    pilot = vendor_pilot
    required = os.getenv('GITHUB_ACTIONS') == 'true' or os.getenv('LMA_REQUIRE_BROWSER_TESTS') == '1'
    try:
        playwright = importlib.import_module('playwright.sync_api')
    except ImportError:
        if required:
            pytest.fail('CI must install Playwright for the individual meaning journey')
        pytest.skip('Install Playwright to run the individual meaning journey')
    executable = os.getenv('LMA_BROWSER_EXECUTABLE') or shutil.which('chromium') or shutil.which('google-chrome')
    originals, trace, original_handle = _sources(pilot), [], pilot.app.handle

    def observed(method, target, headers, body=b''):
        result = original_handle(method, target, headers, body)
        trace.append((method, urlsplit(target).path, headers.get('Origin'), result.status))
        return result

    monkeypatch.setattr(pilot.app, 'handle', observed)
    with playwright.sync_playwright() as runtime:
        if executable is None and not Path(runtime.chromium.executable_path).is_file():
            if required:
                pytest.fail('CI must install Chromium for the individual meaning journey')
            pytest.skip('Install Chromium to run the individual meaning journey')
        browser = runtime.chromium.launch(executable_path=executable, headless=True,
            args=['--ignore-certificate-errors-spki-list=' + pilot.spki, '--no-sandbox'])
        analyst_context, vendor_context = browser.new_context(accept_downloads=True), browser.new_context()
        analyst, vendor = analyst_context.new_page(), vendor_context.new_page()
        try:
            _browser_login(analyst, pilot)
            form = analyst.locator('form[action="/save"]')
            form.locator('input[type="file"]').set_input_files({
                'name': 'dr-policy.txt', 'mimeType': 'text/plain', 'buffer': originals['dr-policy.txt']})
            form.locator('input[name="observed_on"]').fill(pilot.ctx.clock[0].date().isoformat())
            form.get_by_role('button', name='Save evidence and evaluate', exact=True).click()
            _browser_login(vendor, pilot, vendor=True)

            def submit_and_capture(token, name):
                vendor.goto(pilot.origin + '/vendor')
                upload = vendor.locator('form[action="/vendor/submit"]')
                upload.locator('input[name="token"]').fill(token)
                upload.locator('input[type="file"]').set_input_files({
                    'name': name, 'mimeType': 'text/plain', 'buffer': originals[name]})
                upload.locator('select[name="kind"]').select_option('test')
                upload.locator('input[name="observed_on"]').fill(pilot.ctx.clock[0].date().isoformat())
                upload.get_by_role('button', name='Submit evidence to analyst', exact=True).click()
                vendor.get_by_role('heading', name='Submission received', exact=True).wait_for()
                analyst.goto(pilot.origin)
                analyst.get_by_role('button', name='Capture vendor evidence and reassess', exact=True).click()

            for requirement, name in (('ENC-01', 'vendor-tls-scan.txt'), ('BCP-01', 'vendor-dr-test.txt')):
                invitation = analyst.locator('form[action="/vendor-invitation/create"]')
                invitation.locator('select[name="requirement_id"]').select_option(requirement)
                invitation.get_by_role('button', name='Create local vendor invitation', exact=True).click()
                submit_and_capture(analyst.locator('input[readonly]').input_value(), name)

            def meaning_panel(requirement, dimension, value):
                filename = 'vendor-tls-scan.txt' if requirement == 'ENC-01' else 'vendor-dr-test.txt'
                return analyst.locator('.meaning-candidate').filter(has=analyst.locator(
                    f'input[name="requirement_id"][value="{requirement}"]')).filter(
                    has_text=f'Interpretation: {dimension} = {value}').filter(has_text=filename)

            for requirement, dimension, value, decision, rationale in (
                ('ENC-01', 'enabled_version', '12', 'supported', 'The primary TLS 1.2 meaning is explicit.'),
                ('ENC-01', 'enabled_version', '11', 'supported', 'The alternate TLS 1.1 meaning is adverse.'),
                ('ENC-01', 'legacy_rejected', 'True', 'ambiguous', 'Rejection coverage needs clarification.'),
                ('BCP-01', 'completed', 'True', 'supported', 'The source explicitly states completion.'),
                ('BCP-01', 'achieved_rto_minutes', '210', 'supported', 'The exact quoted achieved RTO is 210 minutes.'),
                ('BCP-01', 'achieved_rpo_minutes', '45', 'unsupported', 'This RPO interpretation needs source validation.'),
                ('BCP-01', 'scope_complete', 'False', 'supported', 'The identity-provider exclusion is an adverse exercise scope meaning.'),
            ):
                panel = meaning_panel(requirement, dimension, value)
                requirement_section = panel.locator('xpath=ancestor::details[1]')
                if requirement_section.get_attribute('open') is None:
                    requirement_section.locator('summary').first.click()
                panel.locator('select[name="decision"]').select_option(decision)
                panel.locator('textarea[name="rationale"]').fill(rationale)
                if decision == 'supported':
                    panel.locator('input[name="confirms_meaning"]').check()
                panel.get_by_role('button', name='Record meaning review', exact=True).click()
            challenged = meaning_panel('BCP-01', 'achieved_rpo_minutes', '45')
            assert challenged.locator('option[value="supported"]').is_disabled()
            focused = analyst.locator('#focused-BCP-01')
            focused.locator('textarea[name="rationale"]').fill('Review corrective coverage of the excluded identity provider.')
            focused.locator('input[name="confirms_insufficiency"]').check()
            focused.get_by_role('button', name='Request focused evidence', exact=True).click()
            analyst.get_by_role('button', name='Finish review', exact=True).click()
            analyst.get_by_role('button', name='Create focused local invitation', exact=True).click()
            token = analyst.locator('input[readonly]').input_value()
            question = analyst.locator('blockquote').inner_text()
            assert question and 'This RPO interpretation needs source validation.' not in question
            submit_and_capture(token, 'vendor-dr-response.txt')
            analyst.get_by_text('Earlier completion is stale. Review the changed context and explicitly finish again.', exact=True).wait_for()
            current_tls = meaning_panel('ENC-01', 'enabled_version', '11')
            current_tls.locator('xpath=ancestor::details[1]').locator('summary').first.click()
            assert 'Confirmed adverse meaning' in current_tls.inner_text()
            assert 'Stale context' in analyst.locator('.meaning-history').filter(has_text='BCP-01').first.inner_text()
            analyst.get_by_role('button', name='Finish review', exact=True).click()
            analyst.get_by_role('button', name='Sign out', exact=True).click()
            _browser_login(analyst, pilot)
            with analyst.expect_download() as downloading:
                analyst.get_by_role('link', name='Download assessment package', exact=True).click()
            destination = tmp_path / 'individual-meaning-assessment.zip'
            downloading.value.save_as(str(destination))
            report = _assert_export(destination.read_bytes(), originals, question, token)
            _assert_meanings(report, changed=True)
            assert report['review_completion']['completed_at'] is not None
            assert ANALYST_SESSION not in {item['name'] for item in vendor_context.cookies()}
            assert VENDOR_SESSION not in {item['name'] for item in analyst_context.cookies()}
            assert 'The alternate TLS 1.1 meaning is adverse.' not in vendor.locator('body').inner_text()
            posts = [(path, origin, status) for method, path, origin, status in trace if method == 'POST']
            assert sum(path == '/interpretation/review' for path, _, _ in posts) == 7
            assert {path for path, _, _ in posts} >= {'/follow-up/request', '/follow-up/invite',
                '/vendor/submit', '/vendor-invitation/capture', '/finish', '/logout'}
            assert all(origin == pilot.origin and status in (200, 303) for _, origin, status in posts), trace
        finally:
            vendor_context.close()
            analyst_context.close()
            browser.close()

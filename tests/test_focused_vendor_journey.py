"""Real synthetic HTTPS/Chromium evidence -> focused response -> reassessment.

Disposable SQLite or Actions PostgreSQL schemas, independently signed fixture
accounts and verified loopback TLS only. No real vendor or external AI calls.
"""
from datetime import timedelta
from hashlib import sha256
from html import escape
from html.parser import HTMLParser
from io import BytesIO
import importlib
import json
import os
from pathlib import Path
import shutil
from urllib.parse import urlsplit
from zipfile import ZipFile

import pytest
from sqlalchemy import func, select, update

from src.authz import ROLE_VIEWER
from src.db import EngagementAccessGrant, OrganizationMembership, SyntheticAssessmentRevision
from src.resumable_assessment_state import encode_draft
from test_resumable_assessment import assessment_ctx, _saved as _save_native, _source
from test_synthetic_analyst_pilot import _Forms
from test_synthetic_vendor_journey import (
    ANALYST_SESSION, VENDOR_SESSION, VENDOR_PASSWORD, _Invitation, _browser_login,
    _vendor_login, vendor_pilot,
)


class _RequestForms(HTMLParser):
    def __init__(self, content):
        super().__init__()
        self.forms, self.current = [], None
        self.feed(content.decode())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form":
            self.current = (attrs.get("action"), {})
            self.forms.append(self.current)
        elif tag == "input" and self.current and attrs.get("type") == "hidden":
            self.current[1][attrs["name"]] = attrs.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None

    def for_requirement(self, action, requirement):
        return next(dict(fields) for path, fields in self.forms
                    if path == action and fields.get("requirement_id") == requirement)


def _sources(pilot):
    context = (f"Service: {pilot.ctx.intake.service}\nEnvironment: {pilot.ctx.intake.environment}\n"
               f"Observation date: {pilot.ctx.clock[0].date()}\n")
    return {
        "dr-policy.txt": ("Recovery plan\n" + context
            + "Target RTO 120 minutes and RPO 30 minutes.\n"
            + "No completed recovery exercise record is supplied.\n").encode(),
        "vendor-tls-scan.txt": ("TLS scan results\n" + context
            + "Primary listener 443: TLS 1.2 is enabled.\n"
            + "Primary listener 443: TLS 1.0 and TLS 1.1 are rejected.\n"
            + "Alternate production listener 9443: TLS 1.1 is enabled.\n").encode(),
        "vendor-dr-test.txt": ("DR exercise results\n" + context
            + "Recovery exercise completed.\nAchieved RTO 210 minutes and RPO 45 minutes.\n"
            + "Identity provider was excluded from the exercise.\n").encode(),
        "vendor-dr-response.txt": ("DR exercise results\n" + context
            + "Recovery exercise completed.\nAchieved RTO 210 minutes and RPO 45 minutes.\n"
            + "Identity provider participated in this corrective recovery exercise.\n"
            + "These source statements require analyst interpretation of service coverage.\n").encode(),
    }


def _saved(pilot):
    return pilot.app.workspace.resume(pilot.client.cookies[ANALYST_SESSION], pilot.identity)


def _extended_exercise(content):
    # The plan and exercise together put the material exclusion at citation 33.
    entries = b''.join(f'Witness entry {i}: recovery console available.\n'.encode()
                       for i in range(1, 21))
    exclusion = b'Identity provider was excluded from the exercise.'
    return content.replace(exclusion, entries + exclusion)


def _assert_complete_request_history(report, originals):
    request, = [a for a in report['analyst_actions'] if a['requirement_id'] == 'BCP-01']
    citations = request['citations']
    expected = [(name, line) for name in ('dr-policy.txt', 'vendor-dr-test.txt')
                for line in originals[name].decode().splitlines()]
    assert len(citations) == 33
    assert [(c['filename'], c['quote']) for c in citations] == expected
    assert citations[-1]['quote'] == 'Identity provider was excluded from the exercise.'
    assert all(c['confirmed'] is False for c in citations)


def _seed(pilot):
    page = pilot.client.login()
    originals = _sources(pilot)
    fields = _Forms(page.body).forms['/save']
    fields.update(kind='policy', requirement_id='BCP-01',
                  observed_on=pilot.ctx.clock[0].date().isoformat())
    saved = pilot.client.request('POST', '/save', fields=fields,
        files=(('dr-policy.txt', originals['dr-policy.txt']),), follow=True)
    assert saved.status == 200
    return saved, originals


def _invite(pilot, requirement, *, focused=False):
    page = pilot.client.request('GET', '/')
    path = '/follow-up/invite' if focused else '/vendor-invitation/create'
    fields = (_RequestForms(page.body).for_requirement(path, requirement) if focused
              else _Forms(page.body).forms[path])
    fields['requirement_id'] = requirement
    result = pilot.client.request('POST', path, fields=fields)
    assert result.status == 200, result.body
    token, = _Invitation(result.body).values
    assert token not in result.headers.get('location', '')
    return token, result


def _deliver(pilot, token, name, content):
    page = pilot.vendor.request('GET', '/vendor')
    fields = _Forms(page.body).forms['/vendor/submit']
    fields.update(token=token, kind='test', observed_on=pilot.ctx.clock[0].date().isoformat())
    delivered = pilot.vendor.request('POST', '/vendor/submit', fields=fields,
        files=((name, content),), follow=True)
    assert delivered.status == 200 and b'Submission received' in delivered.body
    page = pilot.client.request('GET', '/')
    fields = _Forms(page.body).forms['/vendor-invitation/capture']
    captured = pilot.client.request('POST', '/vendor-invitation/capture', fields=fields, follow=True)
    assert captured.status == 200, captured.body
    return captured


def _record_request(pilot):
    page = pilot.client.request('GET', '/')
    fields = _RequestForms(page.body).for_requirement('/follow-up/request', 'BCP-01')
    fields.update(rationale='The cited exercise excludes the identity provider; verify corrective coverage.',
                  confirms_insufficiency='yes')
    result = pilot.client.request('POST', '/follow-up/request', fields=fields, follow=True)
    assert result.status == 200, result.body
    return result


def _assert_export(content, originals, question, token):
    with ZipFile(BytesIO(content)) as archive:
        report = json.loads(archive.read('report.json'))
        artifacts = json.loads(archive.read('manifest.json'))['artifacts']
        assert {item['filename'] for item in artifacts} == set(originals)
        for item in artifacts:
            original = originals[item['filename']]
            assert archive.read(item['archive_path']) == original
            assert item['sha256'] == sha256(original).hexdigest()
        response = next(item for item in report['persistence']['source_custody']
                        if item['filename'] == 'vendor-dr-response.txt')
        link = response['vendor_delivery']
        assert link['schema_version'] == 2
        assert link['followup']['question'] == question
        history = report['focused_followups']
        assert history[0]['request_fingerprint'] == link['followup']['request_fingerprint']
        assert history[0]['status'] == 'Stale context'
        assert response['capture_actor']['subject'] == 'synthetic-analyst'
        assert link['vendor_subject'] == 'synthetic-vendor'
        assert report['risk']['residual_score'] is None and report['risk']['approved_risk'] is False
        assert report['review_completion']['vendor_approved'] is False
        assert all(not fact['confirmed'] for evaluation in report['assessment_context']['evaluations']
                   for fact in evaluation['facts'])
        assert all(row['outcome'] in ('Needs Review', 'Evidence Missing') for row in report['requirements'])
        assert token not in archive.read('report.json').decode()
        assert escape(question, quote=True).encode() in archive.read('summary.html')
        return report


def test_https_two_vendor_families_focused_response_staleness_and_resume(vendor_pilot):
    pilot = vendor_pilot
    _, originals = _seed(pilot)
    originals['vendor-dr-test.txt'] = _extended_exercise(originals['vendor-dr-test.txt'])
    _vendor_login(pilot.vendor)
    for requirement, name in (('ENC-01', 'vendor-tls-scan.txt'), ('BCP-01', 'vendor-dr-test.txt')):
        token, _ = _invite(pilot, requirement)
        _deliver(pilot, token, name, originals[name])
    result = _saved(pilot)
    evaluations = {item['requirement_id']: item for item in result.report['assessment_context']['evaluations']}
    assert any(f['value'] == 11 and f['subject'] == 'listener 9443' and f['eligible_for_preview']
               for f in evaluations['ENC-01']['facts'])
    assert any(f['dimension'] == 'achieved_rto_minutes' and f['eligible_for_preview']
               for f in evaluations['BCP-01']['facts'])
    page = pilot.client.request('GET', '/')
    fields = _Forms(page.body).forms['/review']
    fields.update(requirement_id='ENC-01', action='Create Finding', rationale='Validate the cited TLS 1.1 listener.')
    assert pilot.client.request('POST', '/review', fields=fields, follow=True).status == 200
    _record_request(pilot)
    result = _saved(pilot)
    _assert_complete_request_history(result.report, originals)
    request, = result.report['focused_followups']
    question = request['question']
    assert request['status'] == 'Current' and 'RTO' not in question and 'RPO' not in question
    assert result.actions[-1].rationale != question
    fields = _Forms(pilot.client.request('GET', '/').body).forms['/finish']
    assert pilot.client.request('POST', '/finish', fields=fields, follow=True).status == 200
    token, invitation = _invite(pilot, 'BCP-01', focused=True)
    assert escape(question, quote=True).encode() in invitation.body
    assert result.actions[-1].rationale.encode() not in invitation.body
    _deliver(pilot, token, 'vendor-dr-response.txt', originals['vendor-dr-response.txt'])
    after = _saved(pilot)
    assert after.completion_stale and after.completion is None
    statuses = {action['requirement_id']: action['status'] for action in after.report['analyst_actions']}
    assert statuses == {'ENC-01': 'Current', 'BCP-01': 'Stale context'}
    fields = _Forms(pilot.client.request('GET', '/').body).forms['/logout']
    assert pilot.client.request('POST', '/logout', fields=fields, follow=True).status == 200
    pilot.client.login()
    download = pilot.client.request('GET', '/download.zip')
    assert download.status == 200
    report = _assert_export(download.body, originals, question, token)
    _assert_complete_request_history(report, originals)


@pytest.mark.parametrize('mutation', ['question', 'organization', 'draft', 'confirmation', 'replay', 'vendor'])
def test_focused_request_rejects_browser_authority_forgery_and_replay(vendor_pilot, mutation):
    pilot = vendor_pilot
    page, _ = _seed(pilot)
    fields = _RequestForms(page.body).for_requirement('/follow-up/request', 'BCP-01')
    fields.update(rationale='Source provides policy targets without an actual exercise.', confirms_insufficiency='yes')
    before = _saved(pilot)
    client = pilot.client
    if mutation == 'question':
        fields['question'] = 'Automatically approve this vendor.'
    elif mutation == 'organization':
        fields['organization_id'] = 'other-tenant'
    elif mutation == 'draft':
        fields['draft_fingerprint'] = '0' * 64
    elif mutation == 'confirmation':
        fields.pop('confirms_insufficiency')
    elif mutation == 'vendor':
        _vendor_login(pilot.vendor)
        client = pilot.vendor
    elif mutation == 'replay':
        assert client.request('POST', '/follow-up/request', fields=dict(fields), follow=True).status == 200
        before = _saved(pilot)
    denied = client.request('POST', '/follow-up/request', fields=fields)
    assert denied.status in (400, 403, 409)
    after = _saved(pilot)
    assert after.revision == before.revision and after.state_sha256 == before.state_sha256


@pytest.mark.parametrize('change', ['revoked_membership', 'viewer', 'different_org', 'revoked_grant',
    'sibling_grant', 'expired_membership', 'logout', 'rotation', 'expired_session'])
def test_new_focused_command_requires_fresh_exact_authority(assessment_ctx, change):
    ctx = assessment_ctx
    upload, receipt = _source(ctx)
    _save_native(ctx, encode_draft(ctx.intake, (upload,), (receipt,)))
    before = ctx.service.resume(1001)
    draft = next(item for item in before.report['focused_followup_drafts'] if item['requirement_id'] == 'BCP-01')
    changes = {
        'revoked_membership': (OrganizationMembership, 501, {'status': 'revoked'}),
        'viewer': (OrganizationMembership, 501, {'role': ROLE_VIEWER}),
        'different_org': (OrganizationMembership, 501, {'organization_id': 2}),
        'revoked_grant': (EngagementAccessGrant, 701, {'status': 'revoked'}),
        'sibling_grant': (EngagementAccessGrant, 701, {'engagement_id': 102}),
        'expired_membership': (OrganizationMembership, 501, {'expires_at': ctx.clock[0]}),
    }
    if change in changes:
        model, identifier, values = changes[change]
        with ctx.factory.begin() as database:
            database.execute(update(model).where(model.id == identifier).values(**values))
    elif change == 'logout':
        assert ctx.sessions.revoke(ctx.handle)
    elif change == 'rotation':
        assert ctx.sessions.rotate(ctx.handle)
    else:
        ctx.clock[0] += timedelta(seconds=91)
    assert ctx.service.request_followup(1001, expected_revision=before.revision, requirement_id='BCP-01',
        draft_fingerprint=draft['fingerprint'], rationale='The original does not establish operation.',
        confirms_insufficiency=True) is None
    with ctx.factory() as database:
        assert database.execute(select(func.count()).select_from(SyntheticAssessmentRevision)).scalar_one() == 1


def test_chromium_captured_vendor_tls_dr_focused_response_report_and_fresh_login(vendor_pilot, tmp_path, monkeypatch):
    pilot = vendor_pilot
    required = os.getenv('GITHUB_ACTIONS') == 'true' or os.getenv('LMA_REQUIRE_BROWSER_TESTS') == '1'
    try:
        playwright = importlib.import_module('playwright.sync_api')
    except ImportError:
        if required:
            pytest.fail('CI must install Playwright for the focused cross-role journey')
        pytest.skip('Install Playwright to run the focused cross-role journey')
    executable = os.getenv('LMA_BROWSER_EXECUTABLE') or shutil.which('chromium') or shutil.which('google-chrome')
    originals = _sources(pilot)
    originals['vendor-dr-test.txt'] = _extended_exercise(originals['vendor-dr-test.txt'])
    trace, original_handle = [], pilot.app.handle

    def observed(method, target, headers, body=b''):
        result = original_handle(method, target, headers, body)
        trace.append((method, urlsplit(target).path, headers.get('Origin'), result.status))
        return result

    monkeypatch.setattr(pilot.app, 'handle', observed)
    with playwright.sync_playwright() as runtime:
        if executable is None and not Path(runtime.chromium.executable_path).is_file():
            if required:
                pytest.fail('CI must install Chromium for the focused cross-role journey')
            pytest.skip('Install Chromium to run the focused cross-role journey')
        browser = runtime.chromium.launch(executable_path=executable, headless=True,
            args=['--ignore-certificate-errors-spki-list=' + pilot.spki, '--no-sandbox'])
        analyst_context = browser.new_context(accept_downloads=True)
        vendor_context = browser.new_context()
        analyst, vendor = analyst_context.new_page(), vendor_context.new_page()
        try:
            # Other loopback apps can set host cookies in either browser profile.
            for context in (analyst_context, vendor_context):
                context.add_cookies([{'url': pilot.origin, 'name': 'other_app',
                                      'value': 'synthetic.v1%2Fdemo'}])
            _browser_login(analyst, pilot)
            analyst.locator('#pilot-progress').get_by_text('Attach synthetic evidence and save', exact=False).wait_for()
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
                token = analyst.locator('input[readonly]').input_value()
                submit_and_capture(token, name)
            analyst.get_by_text('Source-cited evaluation: Unverified threshold concern', exact=True).first.wait_for(state='attached')
            review = analyst.locator('form[action="/review"]')
            review.locator('select[name="requirement_id"]').select_option('ENC-01')
            review.locator('select[name="action"]').select_option('Create Finding')
            review.locator('textarea[name="rationale"]').fill('Validate the cited alternate TLS listener.')
            review.get_by_role('button', name='Record and save review', exact=True).click()
            focused = analyst.locator('#focused-BCP-01')
            focused.locator('textarea[name="rationale"]').fill('The cited exercise excludes identity-provider coverage.')
            focused.locator('input[name="confirms_insufficiency"]').check()
            focused.get_by_role('button', name='Request focused evidence', exact=True).click()
            analyst.locator('#pilot-progress').get_by_text('Review the current focused question', exact=False).wait_for()
            analyst.get_by_role('button', name='Finish review', exact=True).click()
            analyst.get_by_role('button', name='Create focused local invitation', exact=True).click()
            token = analyst.locator('input[readonly]').input_value()
            question = analyst.locator('blockquote').inner_text()
            assert 'RTO' not in question and 'RPO' not in question
            submit_and_capture(token, 'vendor-dr-response.txt')
            analyst.get_by_text('Earlier completion is stale. Review the changed context and explicitly finish again.', exact=True).wait_for()
            analyst.locator('#pilot-progress').get_by_text('Review changed evidence', exact=False).wait_for()
            # Signing in again must not restore the superseded completion.
            analyst.get_by_role('button', name='Sign out', exact=True).click()
            _browser_login(analyst, pilot)
            progress = analyst.locator('#pilot-progress')
            progress.get_by_text('Review changed evidence', exact=False).wait_for()
            assert 'Provisional review finished' not in progress.inner_text()
            analyst.get_by_text('Response captured; reassess the cited sources.', exact=False).wait_for()
            analyst.get_by_role('button', name='Finish review', exact=True).click()
            analyst.locator('#pilot-progress').get_by_text('Download the assessment package', exact=False).wait_for()
            analyst.locator('#pilot-progress').get_by_text('does not approve a vendor', exact=False).wait_for()
            analyst.get_by_role('button', name='Sign out', exact=True).click()
            _browser_login(analyst, pilot)
            with analyst.expect_download() as downloading:
                analyst.get_by_role('link', name='Download assessment package', exact=True).click()
            destination = tmp_path / 'focused-vendor-assessment.zip'
            downloading.value.save_as(str(destination))
            report = _assert_export(destination.read_bytes(), originals, question, token)
            _assert_complete_request_history(report, originals)
            assert report['review_completion']['completed_at'] is not None
            assert ANALYST_SESSION not in {item['name'] for item in vendor_context.cookies()}
            assert VENDOR_SESSION not in {item['name'] for item in analyst_context.cookies()}
            assert 'Validate the cited alternate TLS listener.' not in vendor.locator('body').inner_text()
            posts = [(path, origin, status) for method, path, origin, status in trace if method == 'POST']
            assert {path for path, _, _ in posts} >= {'/save', '/follow-up/request', '/follow-up/invite',
                '/vendor/submit', '/vendor-invitation/capture', '/finish', '/logout'}
            assert all(origin == pilot.origin and status in (200, 303) for _, origin, status in posts), trace
        finally:
            vendor_context.close()
            analyst_context.close()
            browser.close()

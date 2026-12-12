"""Independent PR70 challenges. Fresh synthetic originals, no benchmark reuse."""
from datetime import date
import pytest
from src.focused_followup import draft_followup
from src.guided_assessment_demo import report_payload
from src.guided_assessment_package import summary_html
from src.organization_methodology import OrganizationMethodology, default_definition
from src.synthetic_analyst_workspace import _render_threshold_evaluation
from src.upload_assessment import Intake, build_assessment, read_upload


def _intake():
    policy = OrganizationMethodology.from_dict(default_definition())
    return Intake('independent-cap-challenge', 'Synthetic vendor', 'Synthetic service',
        'Synthetic assurance challenge', as_of=date(2026, 11, 29),
        organization_id=policy.definition['organization_id'], methodology=policy)


def _source(intake, name, body):
    raw = (f'DR exercise results\nService: {intake.service}\nEnvironment: production\n'
        f'Observation date: {intake.as_of}\n{body}\n').encode()
    return read_upload(intake, name, raw, ('BCP-01',), observed_on=intake.as_of, kind='test')


@pytest.mark.parametrize('reverse', (False, True))
def test_repeated_adverse_citations_do_not_displace_other_adverse_dimension(reverse):
    intake = _intake()
    repetitive = _source(intake, 'rto-heavy.txt', '\n'.join('Achieved RTO 300 minutes.' for _ in range(35)))
    scope_quote = 'Billing dependency was excluded from the recovery exercise.'
    scope = _source(intake, 'scope-exclusion.txt', scope_quote)
    uploads = (scope, repetitive) if reverse else (repetitive, scope)
    draft = draft_followup(build_assessment(intake, uploads), 'BCP-01')
    assert set(draft['dimensions']) == {'achieved_rto_minutes', 'scope_complete'}
    assert 'excluded or untested service dependencies' in draft['question']
    assert len(draft['citations']) <= 32
    assert any(c['filename'] == 'scope-exclusion.txt' and c['quote'] == scope_quote
        for c in draft['citations']), 'The question cites a scope exclusion but omits its only source quotation.'


@pytest.mark.parametrize('reverse', (False, True))
def test_repeated_adverse_citations_keep_both_accounts_for_conflict(reverse):
    intake = _intake()
    adverse = _source(intake, 'adverse.txt', '\n'.join('Achieved RTO 300 minutes.' for _ in range(35)))
    opposing = _source(intake, 'opposing.txt', 'Achieved RTO 120 minutes.')
    uploads = (opposing, adverse) if reverse else (adverse, opposing)
    draft = draft_followup(build_assessment(intake, uploads), 'BCP-01')
    assert draft['dimensions'] == ['conflicting_sources']
    assert {c['filename'] for c in draft['citations']} == {'adverse.txt', 'opposing.txt'}, \
        'The conflict question cites only the adverse side and displaces its opposing source.'


def test_distinct_adverse_overflow_is_disclosed_in_report_and_analyst_surface():
    intake = _intake()
    body = '\n'.join(f'Primary listener {4400 + n}: TLS 1.1 is enabled.' for n in range(40))
    raw = (f'Configuration export\nService: {intake.service}\nEnvironment: production\n'
        f'Observation date: {intake.as_of}\n{body}\n').encode()
    original = read_upload(intake, 'forty-endpoints.txt', raw, ('ENC-01',),
        observed_on=intake.as_of, kind='configuration')
    model = build_assessment(intake, (original,))
    evaluation = next(e for e in model.customer_context['evaluations'] if e['requirement_id'] == 'ENC-01')
    draft = draft_followup(model, 'ENC-01')
    assert len(draft['citations']) == 32
    assert draft['citation_omitted_count'] == 12
    assert draft['citation_limit_notice'] in draft['uncertainties']
    assert '12 additional quotations are omitted' in draft['citation_limit_notice']
    assert 'adverse and opposing accounts' in draft['citation_limit_notice']
    assert draft['citations'][0]['quote'] == 'Primary listener 4400: TLS 1.1 is enabled.'
    for citation in draft['citations']:
        segment = original.evidence.document.segments[int(citation['source_id'].rsplit(':', 1)[1]) - 1]
        assert citation['source_fingerprint'] == original.evidence.fingerprint
        assert citation['location'] == segment.location
        assert citation['quote'] in segment.text
        assert not citation['confirmed']
    report = report_payload(model, ())
    report['focused_followup_drafts'] = [draft]
    assert draft['citation_limit_notice'] in summary_html(report).decode()
    row = next(r for r in report['requirements'] if r['requirement_id'] == 'ENC-01')
    rendered = _render_threshold_evaluation(row, evaluation, draft, None, 'synthetic-csrf', 1, {})
    assert draft['citation_limit_notice'] in rendered
    assert report['risk']['residual_score'] is None
    assert not report['review_completion']['vendor_approved']

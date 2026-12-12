"""Independent synthetic duration challenges; original benchmark inputs stay fixed."""
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from src.focused_followup import draft_followup, record_followup
from src.guided_assessment_demo import package_bytes, report_payload
from src.upload_assessment import Intake, build_assessment, read_upload


def _assessment(body, typed=True):
    intake = Intake('pr70-duration-challenge', 'Synthetic vendor', 'Synthetic service',
        'Independent challenge', as_of=date(2026, 11, 29))
    title = 'DR exercise results' if typed else 'Operational notes'
    content = (f'{title}\nService: {intake.service}\nEnvironment: production\n'
        f'Observation date: 2026-11-29\nRecovery exercise completed.\n{body}').encode()
    upload = read_upload(intake, 'synthetic-duration.txt', content, ('BCP-01',),
        kind='test', observed_on=intake.as_of)
    model = build_assessment(intake, (upload,))
    result = next(item for item in model.customer_context['evaluations']
        if item['requirement_id'] == 'BCP-01')
    return model, result, upload


@pytest.mark.parametrize('typed', [True, False])
@pytest.mark.parametrize('body,affected,unaffected', [
    ('Achieved RTO 4 hours; restoration required an additional 60 minutes for RTO.',
     {'achieved_rto_minutes'}, set()),
    ('Achieved RTO 4 hours. Recovery took 2 more hours.',
     {'achieved_rto_minutes'}, set()),
    ('Achieved RTO 4 hours and RPO 30 minutes; RPO required an additional 60 minutes.',
     {'achieved_rpo_minutes'}, {'achieved_rto_minutes'}),
    ('Achieved RTO 4 hours and RPO 30 minutes; RTO required an additional 60 minutes.',
     {'achieved_rto_minutes'}, {'achieved_rpo_minutes'}),
    ('Achieved RTO 4 hours and RPO 30 minutes; RTO and RPO required an additional 60 minutes.',
     {'achieved_rto_minutes', 'achieved_rpo_minutes'}, set()),
    ('Achieved RTO 4 hours and RPO 30 minutes; recovery required an additional 60 minutes.',
     {'achieved_rto_minutes', 'achieved_rpo_minutes'}, set()),
])
def test_simple_and_coordinated_metrics_retain_additive_uncertainty(typed, body, affected, unaffected):
    model, result, upload = _assessment(body, typed)
    affected_facts = [fact for fact in result['facts'] if fact['dimension'] in affected]
    assert {fact['dimension'] for fact in affected_facts} == affected
    assert all(not fact['eligible_for_preview'] for fact in affected_facts)
    assert all(any('Additive recovery duration' in issue for issue in fact['uncertainties'])
        for fact in affected_facts)
    for fact in affected_facts:
        segment = upload.evidence.document.segments[int(fact['source_id'].rsplit(':', 1)[1])-1]
        assert fact['quote'] == body and fact['quote'] in segment.text
        assert fact['source_fingerprint'] == upload.evidence.fingerprint
        assert not fact['confirmed']
    draft = draft_followup(model, 'BCP-01')
    if typed:
        assert affected <= set(draft['dimensions'])
        assert all(any(fact['dimension'] == dimension and fact['eligible_for_preview']
            for fact in result['facts']) for dimension in unaffected)
    else:
        assert draft['action'] == 'analyst_source_validation'
        assert draft['dimensions'] == ['source_kind']
        assert not any(fact['eligible_for_preview'] for fact in result['facts'])
    assert not result['authoritative']


@pytest.mark.parametrize('minutes,direction', [(239, 'support'), (240, 'support'), (241, 'adverse')])
def test_both_sides_of_customer_boundary_require_complete_duration(minutes, direction):
    body = f'Achieved RTO {minutes} minutes; RTO restoration required an additional 2 minutes.'
    model, result, _ = _assessment(body)
    fact = next(fact for fact in result['facts'] if fact['dimension'] == 'achieved_rto_minutes')
    assert fact['direction'] == direction  # Keep the original scalar as an unconfirmed candidate.
    assert not fact['eligible_for_preview']
    assert result['preview']['outcome_if_confirmed'] != 'Risk Identified'
    assert 'achieved_rto_minutes' in draft_followup(model, 'BCP-01')['dimensions']


@pytest.mark.parametrize('body', [
    'Achieved RTO 240 minutes; RPO required an additional 60 minutes.',
    'Achieved RTO 240 minutes; additional exercise documentation is retained.',
    'Achieved RTO 4 hours and RPO 30 minutes.',
])
def test_other_objective_or_nonduration_continuation_does_not_taint_rto(body):
    _, result, _ = _assessment(body)
    assert any(fact['dimension'] == 'achieved_rto_minutes' and fact['eligible_for_preview']
        for fact in result['facts'])


def test_negated_addendum_remains_uncertain_without_asserting_a_failure():
    _, result, _ = _assessment('Achieved RTO 240 minutes; no additional 60 minutes were required.')
    fact = next(fact for fact in result['facts'] if fact['dimension'] == 'achieved_rto_minutes')
    assert not fact['eligible_for_preview']
    assert result['preview']['outcome_if_confirmed'] != 'Risk Identified'


def _assert_written_duration_provenance_and_governance(model, result, upload, claim):
    before = report_payload(model, ())
    draft = draft_followup(model, 'BCP-01')
    bound = upload.evidence
    raw = bound.source.content
    assert bound.content_sha256 == sha256(raw).hexdigest()
    assert claim.encode() in raw
    assert any(citation['quote'] == claim for citation in draft['citations'])
    for citation in [*result['facts'], *draft['citations']]:
        ordinal = int(citation['source_id'].rsplit(':', 1)[1])
        segment = bound.document.segments[ordinal - 1]
        assert citation['source_id'] == f'{bound.source.document_id}:{ordinal}'
        assert citation['source_fingerprint'] == bound.fingerprint
        assert citation['location'] == segment.location
        assert citation['quote'] in segment.text
        assert citation['confirmed'] is False
    with ZipFile(BytesIO(package_bytes(model, ()))) as archive:
        artifact = json.loads(archive.read('manifest.json'))['artifacts'][0]
        assert archive.read(artifact['archive_path']) == raw
        assert artifact['sha256'] == sha256(raw).hexdigest()
    assert report_payload(model, ()) == before
    assert not result['authoritative'] and not result['semantic_confirmation']
    assert before['risk']['residual_score'] is None
    assert before['risk']['approved_risk'] is False
    assert before['review_completion']['vendor_approved'] is False
    assert all(row.outcome in ('Needs Review', 'Evidence Missing') for row in model.worklist.rows)
    assert all(not fact.confirmed for row in model.worklist.rows for fact in row.review.facts)
    return draft


@pytest.mark.parametrize('typed', [True, False])
@pytest.mark.parametrize('claim,affected,unaffected', [
    ('Achieved RTO 4 hours; restoration required another hour',
     {'achieved_rto_minutes'}, set()),
    ('Achieved RTO 4 hours; restoration required one additional hour.',
     {'achieved_rto_minutes'}, set()),
    ('Achieved RTO 4 hours; restoration required an additional hour.',
     {'achieved_rto_minutes'}, set()),
    ('Achieved RTO 4 hours; restoration required one more hour.',
     {'achieved_rto_minutes'}, set()),
    ('Achieved RTO 3 hours and 30 minutes; restoration required another hour.',
     {'achieved_rto_minutes'}, set()),
    ('Achieved RTO 4 hours and RPO 30 minutes; RPO required another hour.',
     {'achieved_rpo_minutes'}, {'achieved_rto_minutes'}),
    ('Achieved RTO 4 hours and RPO 30 minutes; restoration required another hour.',
     {'achieved_rto_minutes', 'achieved_rpo_minutes'}, set()),
    ('Achieved RTO 241 minutes; RTO required one extra minute.',
     {'achieved_rto_minutes'}, set()),
])
def test_written_addenda_withhold_incomplete_duration_without_inventing_a_total(typed, claim, affected, unaffected):
    body = claim if 'RPO' in claim else claim + '\nAchieved RPO 5 minutes.'
    model, result, upload = _assessment(body, typed)
    mapping = next(item for item in model.scenario.requirements
        if item.requirement.requirement_id == 'BCP-01')
    assert mapping.threshold.max_rto_minutes == 240
    draft = _assert_written_duration_provenance_and_governance(model, result, upload, claim)
    facts = [fact for fact in result['facts'] if fact['dimension'] in affected]
    assert {fact['dimension'] for fact in facts} == affected
    assert all(not fact['eligible_for_preview'] for fact in facts)
    assert all(any('Additive recovery duration' in issue for issue in fact['uncertainties']) for fact in facts)
    assert all(fact['quote'] == claim for fact in facts)
    assert all(fact['value'] in (30, 210, 240, 241) for fact in facts)
    assert result['preview']['outcome_if_confirmed'] not in ('Met', 'Risk Identified')
    if typed:
        assert affected <= set(draft['dimensions'])
        assert draft['action'] == 'vendor_followup'
        for dimension in unaffected:
            assert any(fact['dimension'] == dimension and fact['eligible_for_preview'] for fact in result['facts'])
    else:
        assert draft['action'] == 'analyst_source_validation'
        assert draft['dimensions'] == ['source_kind']
        assert not any(fact['eligible_for_preview'] for fact in result['facts'])


@pytest.mark.parametrize('continuation,eligible', [
    ('another exercise was scheduled', False),
    ('another exercise record is retained', True),
])
def test_another_without_a_duration_preserves_existing_context_rules(continuation, eligible):
    claim = 'Achieved RTO 4 hours; ' + continuation
    model, result, upload = _assessment(claim + '\nAchieved RPO 5 minutes.')
    draft = _assert_written_duration_provenance_and_governance(model, result, upload, claim)
    fact = next(fact for fact in result['facts'] if fact['dimension'] == 'achieved_rto_minutes')
    assert fact['value'] == 240 and fact['direction'] == 'support'
    assert fact['eligible_for_preview'] is eligible
    assert not any('Additive recovery duration' in issue for issue in fact['uncertainties'])
    assert ('achieved_rto_minutes' in draft['dimensions']) is not eligible


def test_written_duration_question_requires_insufficiency_review_and_never_confirms_facts():
    claim = 'Achieved RTO 4 hours; restoration required another hour'
    model, result, upload = _assessment(claim + '\nAchieved RPO 5 minutes.')
    draft = _assert_written_duration_provenance_and_governance(model, result, upload, claim)
    assert 'achieved_rto_minutes' in draft['dimensions']
    assert '240 minutes' in draft['question']
    with pytest.raises(ValueError):
        record_followup(model, (), 'BCP-01', draft_fingerprint=draft['fingerprint'],
            rationale='Unconfirmed duration needs review.', confirms_insufficiency=False,
            recorded_at='2026-11-29T12:00:00+00:00')
    revised, actions, _ = record_followup(model, (), 'BCP-01', draft_fingerprint=draft['fingerprint'],
        rationale='The complete achieved duration is unresolved in the retained quotation.',
        confirms_insufficiency=True, recorded_at='2026-11-29T12:00:00+00:00')
    report = report_payload(revised, actions)
    assert report['risk']['residual_score'] is None
    assert report['risk']['approved_risk'] is False
    assert report['review_completion']['vendor_approved'] is False
    assert all(not fact.confirmed for row in revised.worklist.rows for fact in row.review.facts)


@pytest.mark.parametrize('typed', [True, False])
@pytest.mark.parametrize('metric,continuation,value', [
    ('Achieved RTO 4 hours', 'Restoration required another hour.', 240),
    ('Achieved RTO 4 hours.', 'Recovery took 2 more hours.', 240),
    ('Achieved RTO 3 hours and 30 minutes.', 'Restoration needed one extra hour.', 210),
    ('Achieved RTO 241 minutes.', 'RTO restoration required an additional minute.', 241),
    ('Achieved RTO 4 hours', 'Restoration required another hour on 2026-11-29.', 240),
])
def test_adjacent_additive_duration_requires_analyst_binding_with_separate_citations(typed, metric, continuation, value):
    model, result, upload = _assessment(metric + '\n' + continuation + '\nAchieved RPO 5 minutes.', typed)
    draft = _assert_written_duration_provenance_and_governance(model, result, upload, metric)
    mapping = next(item for item in model.scenario.requirements if item.requirement.requirement_id == 'BCP-01')
    assert mapping.threshold.max_rto_minutes == 240
    fact = next(fact for fact in result['facts'] if fact['dimension'] == 'achieved_rto_minutes')
    assert fact['value'] == value and fact['quote'] == metric
    assert not fact['eligible_for_preview']
    assert any('adjacent-line additive recovery duration' in issue for issue in fact['uncertainties'])
    assert not any(fact['eligible_for_preview'] for fact in result['facts'])
    assert draft['action'] == 'analyst_source_validation' and draft['dimensions'] == ['source_context']
    assert 'complete achieved duration' in draft['question'] and 'same dated exercise/metric' in draft['question']
    assert '240 minutes' in draft['threshold']
    citations = [cite for cite in draft['citations'] if cite['quote'] in (metric, continuation)]
    assert {cite['quote'] for cite in citations} == {metric, continuation}
    assert len({cite['source_id'] for cite in citations}) == 2
    assert all('\n' not in cite['quote'] for cite in citations)
    with pytest.raises(ValueError, match='with an analyst'):
        record_followup(model, (), 'BCP-01', draft_fingerprint=draft['fingerprint'],
            rationale='Bind the neighboring original statements before any vendor question.',
            confirms_insufficiency=True, recorded_at='2026-11-29T12:00:00+00:00')
    assert result['preview']['outcome_if_confirmed'] not in ('Met', 'Risk Identified')


@pytest.mark.parametrize('typed', [True, False])
@pytest.mark.parametrize('continuation', [
    'Another exercise was scheduled.',
    'Another exercise record is retained.',
    'Restoration documentation is retained.',
    'A separate exercise dated 2026-11-28 required another hour.',
    'Restoration required another hour for a separate exercise on 2026-11-28.',
    'Exercise B:\nRestoration required another hour.',
    'Exercise date: 2026-11-28\nRestoration required another hour.',
    'RPO restoration required another hour.',
])
def test_unrelated_or_separate_exercise_next_lines_do_not_qualify_prior_rto(typed, continuation):
    metric = 'Achieved RTO 4 hours'
    model, result, upload = _assessment(metric + '\n' + continuation + '\nAchieved RPO 5 minutes.', typed)
    draft = _assert_written_duration_provenance_and_governance(model, result, upload, metric)
    assert not any('adjacent-line additive recovery duration' in issue
        for source in result['sources'] for issue in source['uncertainties'])
    rto = next(fact for fact in result['facts'] if fact['dimension'] == 'achieved_rto_minutes')
    if 'Exercise date:' in continuation:
        assert not rto['eligible_for_preview']  # Conflicting source dates already require review.
    elif typed:
        assert rto['eligible_for_preview'] and 'achieved_rto_minutes' not in draft['dimensions']
    else:
        assert not rto['eligible_for_preview'] and draft['action'] == 'analyst_source_validation'


def test_adjacent_guard_never_borrows_another_original_or_hides_independent_adverse_evidence():
    metric = 'Achieved RTO 4 hours'
    intake = Intake('pr70-duration-challenge', 'Synthetic vendor', 'Synthetic service',
        'Independent challenge', as_of=date(2026, 11, 29))
    model, result, upload = _assessment(metric + '\nAchieved RPO 5 minutes.')
    unrelated = read_upload(intake, 'separate-exercise.txt',
        b'DR exercise results\nService: Synthetic service\nEnvironment: production\n'
        b'Observation date: 2026-11-28\nRestoration required another hour.',
        ('BCP-01',), kind='test', observed_on=date(2026, 11, 28))
    separate = build_assessment(intake, (upload, unrelated))
    evaluation = next(item for item in separate.customer_context['evaluations'] if item['requirement_id'] == 'BCP-01')
    assert any(fact['dimension'] == 'achieved_rto_minutes' and fact['eligible_for_preview'] for fact in evaluation['facts'])
    assert not any('adjacent-line additive recovery duration' in issue
        for source in evaluation['sources'] for issue in source['uncertainties'])

    qualified, _, qualified_upload = _assessment(metric + '\nRestoration required another hour.')
    adverse = read_upload(intake, 'independent-adverse.txt',
        b'DR exercise results\nService: Synthetic service\nEnvironment: production\n'
        b'Observation date: 2026-11-29\nAchieved RTO 900 minutes.',
        ('BCP-01',), kind='test', observed_on=date(2026, 11, 29))
    mixed = build_assessment(intake, (qualified_upload, adverse))
    draft = draft_followup(mixed, 'BCP-01')
    assert draft['action'] == 'analyst_source_validation'
    assert draft['question'].startswith('First triage the cited unconfirmed candidate threshold breach:')
    assert 'RTO 900 minutes' in draft['question'] and 'maximum 240 minutes' in draft['question']
    assert draft['citations'][0]['filename'] == 'independent-adverse.txt'
    assert any(cite['quote'] == 'Restoration required another hour.' for cite in draft['citations'])
    report = report_payload(mixed, ())
    assert report['risk']['residual_score'] is None and not report['risk']['approved_risk']
    assert not report['review_completion']['vendor_approved']

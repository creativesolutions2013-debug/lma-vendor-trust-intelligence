"""Independent synthetic duration challenges; original benchmark inputs stay fixed."""
from datetime import date

import pytest

from src.focused_followup import draft_followup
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

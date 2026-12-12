"""Explicit section headings cannot turn illustrative/out-of-scope claims into proof."""
from datetime import date

import pytest

from src.focused_followup import draft_followup, record_followup
from src.upload_assessment import Intake, build_assessment, read_upload


CLAIMS = [
    ('ENC-01', 'Configuration export', 'Listener 443: TLS 1.0 is enabled.'),
    ('BCP-01', 'DR exercise results', 'Achieved RTO 300 minutes.'),
]


def _intake():
    return Intake('pr70-section-challenge', 'Synthetic vendor', 'Synthetic service',
        'Independent challenge', as_of=date(2026, 11, 29))


def _upload(intake, family, title, body, filename='synthetic-section.txt'):
    content = (f'{title}\nService: {intake.service}\nEnvironment: production\n'
        f'Observation date: 2026-11-29\n{body}').encode()
    return read_upload(intake, filename, content, (family,),
        kind='configuration' if family == 'ENC-01' else 'test', observed_on=intake.as_of)


def _result(model, family):
    return next(item for item in model.customer_context['evaluations']
        if item['requirement_id'] == family)


@pytest.mark.parametrize('family,title,claim', CLAIMS)
@pytest.mark.parametrize('heading', [
    'Example:', 'Hypothetical:', 'Hypothetical example:', 'Test environment results:',
    'Staging environment observations:', '## Example:', '**Hypothetical:**',
])
def test_explicit_qualified_heading_requires_analyst_binding(family, title, claim, heading):
    intake = _intake()
    upload = _upload(intake, family, title, heading + '\n' + claim)
    model = build_assessment(intake, (upload,))
    result = _result(model, family)
    assert result['facts'] and all(not fact['eligible_for_preview'] for fact in result['facts'])
    assert all(any('section' in issue and 'binding' in issue for issue in fact['uncertainties'])
        for fact in result['facts'])
    assert result['preview']['outcome_if_confirmed'] != 'Risk Identified'
    assert not result['authoritative'] and not result['semantic_confirmation']
    assert 'section boundaries' in result['next_action']
    citations = result['sources'][0]['context_citations']
    assert any(cite['field'] == 'section_context' and cite['quote'] == heading for cite in citations)
    draft = draft_followup(model, family)
    assert draft['action'] == 'analyst_source_validation'
    assert draft['dimensions'] == ['source_context']
    assert any(cite['quote'] == heading for cite in draft['citations'])
    for cite in [*result['facts'], *citations, *draft['citations']]:
        segment = upload.evidence.document.segments[int(cite['source_id'].rsplit(':', 1)[1])-1]
        assert cite['quote'] in segment.text
        assert cite['source_fingerprint'] == upload.evidence.fingerprint
        assert cite['location'] == segment.location
    with pytest.raises(ValueError):
        record_followup(model, (), family, draft_fingerprint=draft['fingerprint'],
            rationale='Validate the supplied section context first.', confirms_insufficiency=True,
            recorded_at='2026-11-29T12:00:00+00:00')
    assert all(not fact.confirmed for row in model.worklist.rows for fact in row.review.facts)


@pytest.mark.parametrize('family,title,claim', CLAIMS)
@pytest.mark.parametrize('heading', ['Example:', 'Hypothetical:', 'Test environment results:'])
def test_inline_qualification_still_abstains(family, title, claim, heading):
    intake = _intake()
    result = _result(build_assessment(intake, (_upload(intake, family, title, heading + ' ' + claim),)), family)
    assert result['facts'] and all(not fact['eligible_for_preview'] for fact in result['facts'])
    assert result['preview']['outcome_if_confirmed'] != 'Risk Identified'


@pytest.mark.parametrize('family,title,claim', [
    ('ENC-01', 'Configuration export', 'Listener 443: TLS 1.0 and TLS 1.1 are disabled.'),
    ('BCP-01', 'DR exercise results', 'Achieved RTO 120 minutes.'),
])
@pytest.mark.parametrize('heading', ['Example:', 'Hypothetical:', 'Test environment results:'])
def test_qualified_sections_cannot_supply_supporting_operating_candidates(family, title, claim, heading):
    intake = _intake()
    model = build_assessment(intake, (_upload(intake, family, title, heading + '\n' + claim),))
    result = _result(model, family)
    assert any(fact['direction'] == 'support' for fact in result['facts'])
    assert all(not fact['eligible_for_preview'] for fact in result['facts'])
    assert result['preview']['outcome_if_confirmed'] != 'Met'
    assert draft_followup(model, family)['action'] == 'analyst_source_validation'


@pytest.mark.parametrize('family,title,claim', CLAIMS)
def test_matching_production_heading_keeps_a_current_technical_candidate(family, title, claim):
    intake = _intake()
    result = _result(build_assessment(intake, (_upload(intake, family, title,
        'Production environment results:\n' + claim),)), family)
    assert any(fact['eligible_for_preview'] for fact in result['facts'])
    assert result['preview']['outcome_if_confirmed'] == 'Risk Identified'
    assert not any('section heading' in issue for issue in result['sources'][0]['uncertainties'])


@pytest.mark.parametrize('family,title,claim', CLAIMS)
def test_no_section_reset_is_guessed_and_independent_source_adverse_is_retained(family, title, claim):
    intake = _intake()
    ambiguous = _upload(intake, family, title,
        'Example:\n' + claim + '\nProduction environment results:\n' + claim)
    independent = _upload(intake, family, title, claim, 'independent-current.txt')
    model = build_assessment(intake, (ambiguous, independent))
    result = _result(model, family)
    assert all(not fact['eligible_for_preview'] for fact in result['facts']
        if fact['document_id'] == ambiguous.evidence.source.document_id)
    assert any(fact['eligible_for_preview'] and fact['direction'] == 'adverse' for fact in result['facts']
        if fact['document_id'] == independent.evidence.source.document_id)
    assert result['preview']['outcome_if_confirmed'] == 'Risk Identified'
    draft = draft_followup(model, family)
    assert draft['action'] == 'analyst_source_validation'
    assert draft['question'].startswith('First triage the cited unconfirmed candidate threshold breach:')

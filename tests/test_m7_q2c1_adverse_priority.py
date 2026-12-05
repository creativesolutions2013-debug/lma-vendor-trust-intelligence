"""Mixed-source adverse-first regressions using fresh synthetic originals only."""
from dataclasses import asdict
from datetime import date
from hashlib import sha256
import json
import re

import pytest

from src.focused_followup import draft_followup, record_followup
from src.guided_assessment_demo import report_payload
from src.organization_methodology import OrganizationMethodology, default_definition
from src.upload_assessment import Intake, build_assessment, read_upload


def _source(intake, requirement, name, header, body):
    raw = (f"{header}\nService: {intake.service}\nEnvironment: production\n"
           f"Observation date: {intake.as_of}\n{body}\n").encode()
    return read_upload(intake, name, raw, (requirement,), observed_on=intake.as_of,
                       kind="configuration" if requirement == "ENC-01" else "test")


def _assert_exact_provenance(uploads, citations):
    bounds = {upload.evidence.document.filename: upload.evidence for upload in uploads}
    for bound in bounds.values():
        raw_hash = sha256(bound.source.content).hexdigest()
        assert bound.content_sha256 == raw_hash
        canonical = {"metadata": {key: value for key, value in asdict(bound.source).items()
                                   if key != "content"},
                     "content_sha256": raw_hash, "parsed_document": asdict(bound.document)}
        encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"), default=lambda value: value.isoformat())
        assert bound.fingerprint == sha256(encoded.encode()).hexdigest()
    for citation in citations:
        bound = bounds[citation["filename"]]
        ordinal = int(citation["source_id"].rsplit(":", 1)[1])
        segment = bound.document.segments[ordinal - 1]
        assert citation["document_id"] == bound.source.document_id
        assert citation["source_id"] == f"{bound.source.document_id}:{ordinal}"
        assert citation["source_fingerprint"] == bound.fingerprint
        assert citation["location"] == segment.location
        assert citation["quote"] and citation["quote"] in segment.text
        assert citation["quote"] in bound.source.content.decode()
        assert citation.get("confirmed", False) is False


def _prioritizes_adverse(text, requirement):
    """Check meaning and ordering without prescribing one exact sentence."""
    lowered = text.casefold()
    type_match = re.search(r"source[- ](?:type|kind)|genre", lowered)
    leading = lowered[:type_match.start()] if type_match else lowered
    if requirement == "ENC-01":
        return ("tls" in leading and "1.1" in leading and "1.2" in leading
                and bool(re.search(r"below|noncompliant|weak|deprecated|minimum|breach", leading)))
    return ("rto" in leading and "300" in leading and "240" in leading
            and bool(re.search(r"above|exceed|breach|miss|beyond|greater", leading)))


@pytest.mark.parametrize("requirement", ("ENC-01", "BCP-01"), ids=("tls", "dr"))
@pytest.mark.parametrize("untyped_first", (False, True), ids=("typed-first", "untyped-first"))
def test_eligible_adverse_precedes_other_source_type_review(requirement, untyped_first):
    policy = OrganizationMethodology.from_dict(default_definition())
    intake = Intake("adverse-priority-synthetic", "Synthetic Alder", "Synthetic Alder service",
        "Synthetic review priority", as_of=date(2026, 11, 29),
        organization_id=policy.definition["organization_id"], methodology=policy)
    if requirement == "ENC-01":
        typed = _source(intake, requirement, "typed-adverse.txt", "Configuration export",
            "Alternate production listener 9443: TLS 1.1 is enabled.")
        untyped = _source(intake, requirement, "untyped-current.txt", "Operator notes",
            "Primary production listener 7443: TLS 1.2 is enabled.")
        dimension, value = "enabled_version", 11
    else:
        typed = _source(intake, requirement, "typed-adverse.txt", "DR exercise results",
            "Recovery exercise completed.\nAchieved RTO 300 minutes and RPO 8 minutes.")
        untyped = _source(intake, requirement, "untyped-current.txt", "Operator notes",
            "The recovery exercise achieved RTO 70 minutes and RPO 4 minutes.")
        dimension, value = "achieved_rto_minutes", 300
    uploads = (untyped, typed) if untyped_first else (typed, untyped)
    model = build_assessment(intake, uploads)
    before = report_payload(model, ())
    evaluation = next(item for item in model.customer_context["evaluations"]
                      if item["requirement_id"] == requirement)
    adverse = [fact for fact in evaluation["facts"] if fact["filename"] == "typed-adverse.txt"
               and fact["dimension"] == dimension and fact["value"] == value]
    assert adverse and all(fact["eligible_for_preview"] and fact["direction"] == "adverse"
                           for fact in adverse)
    untyped_facts = [fact for fact in evaluation["facts"] if fact["filename"] == "untyped-current.txt"]
    assert untyped_facts and all(not fact["eligible_for_preview"] for fact in untyped_facts)
    assert all(fact["confirmed"] is False for fact in evaluation["facts"])
    draft = draft_followup(model, requirement)
    assert draft["action"] == "analyst_source_validation"
    assert any("kind" in uncertainty or "type" in uncertainty for uncertainty in draft["uncertainties"])
    assert any(citation["filename"] == "typed-adverse.txt" and citation["quote"] == adverse[0]["quote"]
               for citation in draft["citations"])
    citations = [*evaluation["facts"], *draft["citations"],
        *(citation for source in evaluation["sources"] for citation in source["context_citations"])]
    _assert_exact_provenance(uploads, citations)
    with pytest.raises(ValueError):
        record_followup(model, (), requirement, draft_fingerprint=draft["fingerprint"],
            rationale="Review source types internally before deciding whether anything is missing.",
            confirms_insufficiency=True, recorded_at="2026-11-29T12:00:00+00:00")
    assert report_payload(model, ()) == before
    assert before["risk"]["residual_score"] is None
    assert before["risk"]["approved_risk"] is False
    assert before["review_completion"]["vendor_approved"] is False
    assert all(row.outcome in ("Needs Review", "Evidence Missing") for row in model.worklist.rows)
    assert all(not fact.confirmed for row in model.worklist.rows for fact in row.review.facts)

    failures = []
    for label, text in (("draft question", draft["question"]),
                        ("evaluation next_action", evaluation["next_action"])):
        if not _prioritizes_adverse(text, requirement):
            failures.append(f"{label} does not lead with the eligible adverse claim/threshold: {text}")
    if draft["citations"][0]["filename"] != "typed-adverse.txt":
        failures.append("draft citations put source-kind review before the eligible adverse source")
    assert not failures, "\n".join(failures)


@pytest.mark.parametrize('requirement', ('ENC-01', 'BCP-01'))
def test_ineligible_adverse_claim_is_not_promoted_to_eligible_exception_priority(requirement):
    policy = OrganizationMethodology.from_dict(default_definition())
    intake = Intake('priority-ineligible', 'Synthetic Alder', 'Synthetic Alder service',
        'Synthetic priority boundary', as_of=date(2026, 11, 29),
        organization_id=policy.definition['organization_id'], methodology=policy)
    body = ('Alternate listener 9443: TLS 1.1 is enabled.' if requirement == 'ENC-01'
            else 'Achieved RTO 300 minutes.')
    original = _source(intake, requirement, 'untyped-adverse.txt', 'Operator notes', body)
    model = build_assessment(intake, (original,))
    evaluation = next(item for item in model.customer_context['evaluations'] if item['requirement_id'] == requirement)
    assert any(fact['direction'] == 'adverse' for fact in evaluation['facts'])
    assert not any(fact['eligible_for_preview'] for fact in evaluation['facts'])
    draft = draft_followup(model, requirement)
    assert draft['question'].startswith('Review the already supplied')
    assert evaluation['next_action'].startswith('Review the already supplied')
    assert draft['action'] == 'analyst_source_validation'
    _assert_exact_provenance((original,), draft['citations'])


def test_long_endpoint_keeps_priority_bounded_and_full_original_citation():
    policy = OrganizationMethodology.from_dict(default_definition())
    intake = Intake('priority-long', 'Synthetic Alder', 'Synthetic Alder service',
        'Synthetic bounded priority', as_of=date(2026, 11, 29),
        organization_id=policy.definition['organization_id'], methodology=policy)
    body = 'Listener ' + 'x' * 1300 + ': TLS 1.1 is enabled.'
    typed = _source(intake, 'ENC-01', 'long-typed.txt', 'Configuration export', body)
    untyped = _source(intake, 'ENC-01', 'current-notes.txt', 'Operator notes',
        'Primary listener 7443: TLS 1.2 is enabled.')
    model = build_assessment(intake, (untyped, typed))
    evaluation = next(item for item in model.customer_context['evaluations'] if item['requirement_id'] == 'ENC-01')
    assert any(fact['eligible_for_preview'] and fact['direction'] == 'adverse' for fact in evaluation['facts'])
    draft = draft_followup(model, 'ENC-01')
    assert draft['question'].startswith('First triage') and len(draft['question']) <= 1200
    assert draft['citations'][0]['quote'] == body
    assert draft['action'] == 'analyst_source_validation'
    _assert_exact_provenance((typed, untyped), draft['citations'])


@pytest.mark.parametrize('untyped_first', (False, True), ids=('typed-first', 'untyped-first'))
def test_leading_eligible_exception_keeps_its_quote_at_citation_cap(untyped_first):
    policy = OrganizationMethodology.from_dict(default_definition())
    intake = Intake('priority-citation-cap', 'Synthetic Alder', 'Synthetic Alder service',
        'Synthetic mixed-source citation boundary', as_of=date(2026, 11, 29),
        organization_id=policy.definition['organization_id'], methodology=policy)
    body = '\n'.join(f'Achieved RTO {300 + n} minutes.' for n in range(35))
    untyped = _source(intake, 'BCP-01', 'untyped-many.txt', 'Operator notes', body)
    typed = _source(intake, 'BCP-01', 'typed-priority.txt', 'DR exercise results',
        'Achieved RTO 900 minutes and RPO 8 minutes.')
    uploads = (untyped, typed) if untyped_first else (typed, untyped)
    model = build_assessment(intake, uploads)
    before = report_payload(model, ())
    draft = draft_followup(model, 'BCP-01')
    assert draft['action'] == 'analyst_source_validation'
    assert '900' in draft['question'] and '240' in draft['question']
    assert len(draft['citations']) == 32
    _assert_exact_provenance(uploads, draft['citations'])
    assert any(citation['filename'] == 'untyped-many.txt' for citation in draft['citations'])
    assert report_payload(model, ()) == before
    assert before['risk']['residual_score'] is None and not before['risk']['approved_risk']
    assert not before['review_completion']['vendor_approved']
    assert draft['citations'][0]['filename'] == 'typed-priority.txt'
    assert draft['citations'][0]['quote'] == 'Achieved RTO 900 minutes and RPO 8 minutes.'

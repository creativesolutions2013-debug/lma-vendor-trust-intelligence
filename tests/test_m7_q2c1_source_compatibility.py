"""Fresh synthetic source-compatibility regressions, not the M7-Q2B case set.

These authored variations test the missing-genre boundary. They are neither
independently adjudicated quality labels nor measurements of accuracy or ROI.
"""
from dataclasses import asdict
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

from src.focused_followup import draft_followup, record_followup
from src.guided_assessment_demo import package_bytes, report_payload
from src.organization_methodology import OrganizationMethodology, default_definition
from src.upload_assessment import Intake, build_assessment, read_upload
from src.resumable_assessment_state import encode_draft
from src.synthetic_analyst_workspace import PilotWorkspace, render_workspace
from test_resumable_assessment import assessment_ctx, _source
from test_synthetic_vendor_handoff import handoff_ctx


@pytest.fixture
def intake():
    policy = OrganizationMethodology.from_dict(default_definition())
    return Intake("m7-q2c1-fresh", "Synthetic Juniper", "Synthetic Juniper reporting",
        "Synthetic quality regression", as_of=date(2026, 11, 29),
        organization_id=policy.definition["organization_id"], methodology=policy)


def _original(intake, body, *, title="Operational notes for synthetic review",
              service=None, environment="production", observed="2026-11-29", extra=""):
    return (f"{title}\nService: {service or intake.service}\nEnvironment: {environment}\n"
            f"Observation date: {observed}\n{extra}{body}\n").encode()


def _upload(intake, family, content, *, kind=None, filename="neutral-original.txt"):
    return read_upload(intake, filename, content, (family,),
        kind=kind or ("configuration" if family == "ENC-01" else "test"),
        observed_on=intake.as_of)


def _evaluation(model, family):
    return next(item for item in model.customer_context["evaluations"]
                if item["requirement_id"] == family)


def _assert_provenance(upload, citations):
    bound = upload.evidence
    assert bound.content_sha256 == sha256(bound.source.content).hexdigest()
    metadata = {key: value for key, value in asdict(bound.source).items() if key != "content"}
    canonical = {"metadata": metadata, "content_sha256": bound.content_sha256,
                 "parsed_document": asdict(bound.document)}
    encoded = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
        default=lambda value: value.isoformat() if type(value) is date else pytest.fail("Unexpected fingerprint type"))
    assert bound.fingerprint == sha256(encoded.encode()).hexdigest()
    segments = {f"{bound.source.document_id}:{ordinal}": part
                for ordinal, part in enumerate(bound.document.segments, 1)}
    raw = bound.source.content.decode("utf-8")
    for citation in citations:
        assert citation["source_fingerprint"] == bound.fingerprint
        segment = segments[citation["source_id"]]
        assert citation["location"] == segment.location
        assert citation["quote"] and citation["quote"] in segment.text
        assert citation["quote"] in raw
        assert citation.get("confirmed", False) is False


def _assert_no_approval(model):
    report = report_payload(model, ())
    assert report["risk"]["residual_score"] is None
    assert report["risk"]["approved_risk"] is False
    assert report["review_completion"]["vendor_approved"] is False
    assert all(row.outcome in ("Needs Review", "Evidence Missing") for row in model.worklist.rows)
    assert all(not fact.confirmed for row in model.worklist.rows for fact in row.review.facts)


FRESH_CLAIMS = (
    ("ENC-01", "Traffic on production gateway port 7443 accepts TLS 1.1.",
     "enabled_version", 11, "adverse"),
    ("ENC-01", "Primary listener 7443: TLS 1.0 and TLS 1.1 are disabled.",
     "legacy_rejected", True, "support"),
    ("BCP-01", "The recovery exercise achieved RTO 300 minutes and RPO 8 minutes.",
     "achieved_rto_minutes", 300, "adverse"),
    ("BCP-01", "We observed RTO 95 minutes and RPO 4 minutes.",
     "achieved_rto_minutes", 95, "support"),
    ("BCP-01", "Measured RTO 2 hours and RPO 6 minutes.",
     "achieved_rto_minutes", 120, "support"),
    ("BCP-01", "Actual RTO 1 hour and 25 minutes.",
     "achieved_rto_minutes", 85, "support"),
)


@pytest.mark.parametrize("family,body,dimension,value,direction", FRESH_CLAIMS)
def test_fresh_originals_keep_unconfirmed_claims_without_inventing_source_kind(
        intake, family, body, dimension, value, direction):
    original = _upload(intake, family, _original(intake, body))
    model = build_assessment(intake, (original,))
    before = report_payload(model, ())
    result = _evaluation(model, family)
    source = result["sources"][0]
    assert source["source_kind_status"] == "unresolved"
    assert source["extracted"]["kind"] is None
    assert any((fact["dimension"], fact["value"], fact["direction"]) == (dimension, value, direction)
               for fact in result["facts"])
    assert result["facts"] and all(not fact["eligible_for_preview"] for fact in result["facts"])
    assert all(fact["uncertainties"] for fact in result["facts"])
    assert result["preview"]["outcome_if_confirmed"] not in ("Met", "Risk Identified")
    draft = draft_followup(model, family)
    assert draft["action"] == "analyst_source_validation"
    assert draft["dimensions"] == ["source_kind"]
    assert draft["question"].startswith("Review the already supplied")
    assert draft["citations"]
    assert draft["policy_version"] == intake.methodology.definition["version"]
    _assert_provenance(original, result["facts"] + source["context_citations"] + draft["citations"])
    assert report_payload(model, ()) == before
    _assert_no_approval(model)


@pytest.mark.parametrize("kind,filename", [
    ("test", "DR-exercise-results.txt"), ("configuration", "configuration-export.txt"),
    ("policy", "policy.txt"), ("assertion", "ordinary-notes.txt"),
])
def test_declaration_and_filename_cannot_supply_missing_source_kind(intake, kind, filename):
    original = _upload(intake, "BCP-01", _original(intake, "Achieved RTO 310 minutes."),
                       kind=kind, filename=filename)
    result = _evaluation(build_assessment(intake, (original,)), "BCP-01")
    assert result["sources"][0]["source_kind_status"] == "unresolved"
    assert result["sources"][0]["extracted"]["kind"] is None
    assert result["facts"] and all(not fact["eligible_for_preview"] for fact in result["facts"])


@pytest.mark.parametrize("changes", [
    {"observed": "2023-11-29"}, {"observed": "2099-11-29"},
    {"observed": "2026-99-99"}, {"service": "Synthetic other service"},
    {"environment": "test"}, {"extra": "Service: Conflicting synthetic service\n"},
    {"extra": "Observation date: 2026-11-28\n"},
    {"title": "These are not DR exercise results."},
    {"title": "DR exercise results\nConfiguration export"},
])
def test_source_context_problems_do_not_become_operating_proof_or_kind_only_review(intake, changes):
    original = _upload(intake, "BCP-01", _original(intake, "Achieved RTO 310 minutes.", **changes))
    model = build_assessment(intake, (original,))
    result = _evaluation(model, "BCP-01")
    assert result["facts"] and not any(fact["eligible_for_preview"] for fact in result["facts"])
    assert result["preview"]["outcome_if_confirmed"] not in ("Met", "Risk Identified")
    draft = draft_followup(model, "BCP-01")
    assert draft["action"] == "vendor_followup"
    assert draft["dimensions"] == ["source_context"]
    if "not DR" in changes.get("title", "") or "\nConfiguration" in changes.get("title", ""):
        assert result["sources"][0]["source_kind_status"] == "contradictory"
    _assert_provenance(original, result["facts"] + draft["citations"])
    _assert_no_approval(model)


@pytest.mark.parametrize("family,body", [
    ("BCP-01", 'Historical quotation: "Achieved RTO 70 minutes and RPO 3 minutes."'),
    ("BCP-01", "If the exercise completes, achieved RTO 70 minutes may be possible."),
    ("ENC-01", "A TLS 1.0 handshake succeeded against the endpoint."),
])
def test_historical_and_unsupported_clauses_still_abstain(intake, family, body):
    original = _upload(intake, family, _original(intake, body))
    model = build_assessment(intake, (original,))
    result = _evaluation(model, family)
    assert result["facts"] and not any(fact["eligible_for_preview"] for fact in result["facts"])
    assert draft_followup(model, family)["dimensions"] == (["source_kind"] if family == 'ENC-01' else ["source_context"])
    assert not any(fact["dimension"].startswith("achieved_") for fact in result["facts"])
    _assert_provenance(original, result["facts"])
    _assert_no_approval(model)


def test_mixed_sources_retain_untyped_adverse_claim_for_analyst_validation(intake):
    clear = _upload(intake, "BCP-01", _original(intake,
        "Recovery exercise completed.\nAchieved RTO 70 minutes and RPO 4 minutes.",
        title="DR exercise results"), filename="stated-type.txt")
    unresolved = _upload(intake, "BCP-01", _original(intake,
        "The recovery exercise achieved RTO 320 minutes."))
    model = build_assessment(intake, (clear, unresolved))
    result = _evaluation(model, "BCP-01")
    statuses = {source["filename"]: source["source_kind_status"] for source in result["sources"]}
    assert statuses == {"stated-type.txt": "stated", "neutral-original.txt": "unresolved"}
    uncertain_facts = [fact for fact in result["facts"] if fact["filename"] == "neutral-original.txt"]
    assert any(fact["dimension"] == "achieved_rto_minutes" and fact["value"] == 320
               and fact["direction"] == "adverse" for fact in uncertain_facts)
    assert all(not fact["eligible_for_preview"] for fact in uncertain_facts)
    draft = draft_followup(model, "BCP-01")
    assert draft["action"] == "analyst_source_validation"
    assert any(cite["filename"] == "neutral-original.txt" and "320 minutes" in cite["quote"]
               for cite in draft["citations"])
    _assert_no_approval(model)


def test_analyst_source_validation_cannot_be_recorded_as_a_vendor_request(intake):
    original = _upload(intake, "BCP-01", _original(intake, "Achieved RTO 310 minutes."))
    model = build_assessment(intake, (original,))
    before = report_payload(model, ())
    draft = draft_followup(model, "BCP-01")
    with pytest.raises(ValueError):
        record_followup(model, (), "BCP-01", draft_fingerprint=draft["fingerprint"],
            rationale="I confirm insufficiency; do not send a metadata-only request.",
            confirms_insufficiency=True, recorded_at="2026-11-29T12:00:00+00:00")
    assert report_payload(model, ()) == before
    _assert_no_approval(model)


def test_bounded_source_validation_citations_keep_late_adverse_claim_first(intake):
    body = '\n'.join(f'Achieved RTO {n} minutes.' for n in range(1, 36)) + '\nAchieved RTO 330 minutes.'
    original = _upload(intake, 'BCP-01', _original(intake, body))
    draft = draft_followup(build_assessment(intake, (original,)), 'BCP-01')
    assert draft['action'] == 'analyst_source_validation'
    assert len(draft['citations']) == 32
    assert draft['citations'][0]['quote'] == 'Achieved RTO 330 minutes.'
    _assert_provenance(original, draft['citations'])


def test_untyped_port_claim_with_wrong_local_environment_cannot_be_kind_only_review(intake):
    original = _upload(intake, 'ENC-01', _original(intake,
        'Traffic on test gateway port 7443 accepts TLS 1.1.'))
    model = build_assessment(intake, (original,))
    result = _evaluation(model, 'ENC-01')
    assert result['facts'] and not any(fact['eligible_for_preview'] for fact in result['facts'])
    assert result['facts'][0]['local_context_uncertainties']
    assert draft_followup(model, 'ENC-01')['action'] == 'vendor_followup'
    assert draft_followup(model, 'ENC-01')['dimensions'] == ['source_context']


def test_original_and_explicit_derived_envelope_keep_distinct_bytes_and_citations(intake):
    raw = _original(intake, "Achieved RTO 310 minutes and RPO 7 minutes.")
    derived = b"DR exercise results\n" + raw
    original = _upload(intake, "BCP-01", raw)
    envelope = _upload(intake, "BCP-01", derived)
    assert original.evidence.content_sha256 != envelope.evidence.content_sha256
    assert original.evidence.fingerprint != envelope.evidence.fingerprint
    for upload, expected_bytes, status in ((original, raw, "unresolved"), (envelope, derived, "stated")):
        model = build_assessment(intake, (upload,))
        result = _evaluation(model, "BCP-01")
        assert result["sources"][0]["source_kind_status"] == status
        assert any(fact["eligible_for_preview"] for fact in result["facts"]) is (status == "stated")
        _assert_provenance(upload, result["facts"] + result["sources"][0]["context_citations"])
        with ZipFile(BytesIO(package_bytes(model, ()))) as archive:
            artifact = json.loads(archive.read("manifest.json"))["artifacts"][0]
            assert archive.read(artifact["archive_path"]) == expected_bytes
            assert artifact["sha256"] == sha256(expected_bytes).hexdigest()
        _assert_no_approval(model)


def test_saved_source_validation_cannot_be_requested_or_invited_and_keeps_original_zip(handoff_ctx):
    ctx = handoff_ctx
    raw = _original(ctx.intake, 'Achieved RTO 310 minutes.', observed=ctx.intake.as_of.isoformat())
    upload, receipt = _source(ctx, 'untyped-original.txt', raw, kind='test')
    saved = ctx.service.save(1001, expected_revision=1,
        draft=encode_draft(ctx.intake, (upload,), (receipt,)))
    assert saved is not None
    before = ctx.service.resume(1001)
    draft = next(item for item in before.report['focused_followup_drafts'] if item['requirement_id'] == 'BCP-01')
    assert draft['action'] == 'analyst_source_validation'
    assert ctx.service.request_followup(1001, expected_revision=before.revision, requirement_id='BCP-01',
        draft_fingerprint=draft['fingerprint'], rationale='I reviewed the current source.',
        confirms_insufficiency=True) is None
    fields = dict(requirement_id='BCP-01', draft_fingerprint=draft['fingerprint'],
        rationale='I reviewed the source.', confirms_insufficiency='yes')
    assert not PilotWorkspace(ctx.factory, ctx.intake).request_followup(ctx.handle, ctx.identity, before.revision, fields)
    assert ctx.handoff.create(ctx.handle, ctx.identity, before.revision, 'BCP-01', followup=True) is None
    after = ctx.service.resume(1001)
    assert (after.revision, after.state_sha256, after.report) == (before.revision, before.state_sha256, before.report)
    html = render_workspace(ctx.intake, after, 'synthetic-csrf')
    assert 'Analyst source validation (not a vendor question)' in html
    assert 'id="focused-BCP-01"' not in html
    with ZipFile(BytesIO(after.package)) as archive:
        artifact = next(item for item in json.loads(archive.read('manifest.json'))['artifacts']
                        if item['filename'] == 'untyped-original.txt')
        assert archive.read(artifact['archive_path']) == raw
        assert b'Analyst source validation' in archive.read('summary.html')
    _assert_no_approval(after.model)

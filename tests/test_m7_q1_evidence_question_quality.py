"""M7-Q1 synthetic evidence-to-question regression gate.

This is an authored quality contract, not independent human adjudication or
real-world accuracy measurement. It reuses the current M7 assessment path and
existing M5C/M6 study methodology without changing their source artifacts.
"""
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from hashlib import sha256
import json

import pytest

from src.focused_followup import draft_followup
from src.guided_assessment_demo import report_payload
from src.organization_methodology import OrganizationMethodology, default_definition
from src.upload_assessment import Intake, build_assessment
from test_focused_followup import recovery, source, tls


@dataclass(frozen=True)
class QualityCase:
    case_id: str
    requirement_id: str
    uploads: tuple
    dimensions: tuple[str, ...]
    required_words: tuple[str, ...] = ()
    forbidden_words: tuple[str, ...] = ()


@pytest.fixture
def intake():
    methodology = OrganizationMethodology.from_dict(default_definition())
    return Intake("m7-q1-synthetic", "Synthetic vendor", "Synthetic analytics",
        "Synthetic reporting", as_of=date(2026, 11, 29),
        organization_id=methodology.definition["organization_id"],
        methodology=methodology)


def _cases(intake):
    return (
        QualityCase("tls-explicit-weak-alternate", "ENC-01", (
            tls(intake, "weak.txt", kind="configuration",
                body="Alternate production listener 9443: TLS 1.1 is enabled."),),
            ("enabled_version",), ("listener 9443", "minimum TLS 1.2")),
        QualityCase("tls-complete-single-listener", "ENC-01", (
            tls(intake, "config.txt", kind="configuration"),
            tls(intake, "scan.txt", kind="test")),
            ("endpoint_scope",), ("remaining endpoints",),
            ("protocol-rejection",)),
        QualityCase("tls-mismatched-source-endpoints", "ENC-01", (
            tls(intake, "primary-config.txt", kind="configuration"),
            tls(intake, "alternate-scan.txt", kind="test",
                body="Alternate listener 9443: TLS 1.2 is enabled.\n"
                     "Alternate listener 9443: TLS 1.0 and TLS 1.1 are disabled.")),
            ("configuration", "operating_test", "endpoint_scope"),
            ("alternate listener 9443", "primary listener 443")),
        QualityCase("dr-policy-is-not-operation", "BCP-01", (
            source(intake, "plan.txt", "Target RTO 30 minutes and target RPO 5 minutes.",
                   kind="policy"),),
            ("completed", "achieved_rto_minutes", "achieved_rpo_minutes", "scope_complete"),
            ("completed full-service recovery exercise", "policy targets do not supply operating results")),
        QualityCase("dr-achieved-metrics-no-repeat", "BCP-01", (
            recovery(intake),),
            ("scope_complete",), ("tested service/dependency inventory",),
            ("provide achieved RTO",)),
        QualityCase("dr-excluded-dependency", "BCP-01", (
            recovery(intake, body="Recovery exercise completed.\n"
                "Achieved RTO 30 minutes and RPO 5 minutes.\n"
                "Identity service was excluded from the exercise."),),
            ("scope_complete",), ("excluded or untested",)),
        QualityCase("dr-separate-exercises-no-stitching", "BCP-01", (
            recovery(intake, "first.txt", "Recovery exercise completed.\nAchieved RTO 30 minutes."),
            recovery(intake, "second.txt", "Recovery exercise completed.\nAchieved RPO 5 minutes.")),
            ("exercise_binding",),
            ("same dated exercise", "do not combine metrics")),
    )


def _assert_source_bound(draft, uploads):
    assert draft["citations"], "A proposed technical question must retain its source basis"
    segments = {}
    for upload in uploads:
        bound = upload.evidence
        # Recompute byte and canonical metadata/document hashes independently.
        raw_hash = sha256(bound.source.content).hexdigest()
        assert bound.content_sha256 == raw_hash
        metadata = {key: value for key, value in asdict(bound.source).items()
                    if key != "content"}
        payload = {"metadata": metadata, "content_sha256": raw_hash,
                   "parsed_document": asdict(bound.document)}
        def encode(value):
            if type(value) is date:
                return value.isoformat()
            raise AssertionError("Unexpected fingerprint type")
        expected = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
            separators=(",", ":"), default=encode).encode()).hexdigest()
        assert bound.fingerprint == expected
        raw = bound.source.content.decode("utf-8-sig")
        for part in bound.document.segments:
            assert part.text in raw
            segments[(bound.document.filename, expected, part.location)] = part.text
    for cite in draft["citations"]:
        key = (cite["filename"], cite["source_fingerprint"], cite["location"])
        assert key in segments
        assert cite["quote"] and cite["quote"] in segments[key]
        assert cite["confirmed"] is False


@pytest.mark.parametrize("case_index", range(7))
def test_m7_q1_evidence_question_quality_contract(intake, case_index):
    case = _cases(intake)[case_index]
    model = build_assessment(intake, case.uploads)
    before = report_payload(model, ())
    draft = draft_followup(model, case.requirement_id)
    assert draft is not None, case.case_id
    if case.case_id == "dr-separate-exercises-no-stitching":
        assert "exercise_binding" in draft["dimensions"], case.case_id
    else:
        assert tuple(draft["dimensions"]) == case.dimensions, case.case_id
    for phrase in case.required_words:
        assert phrase in draft["question"], case.case_id
    for phrase in case.forbidden_words:
        assert phrase not in draft["question"], case.case_id
    assert draft["requirement_id"] == case.requirement_id
    assert draft["policy_version"] == intake.methodology.definition["version"]
    assert draft["uncertainties"] and draft["fingerprint"]
    _assert_source_bound(draft, case.uploads)
    assert report_payload(model, ()) == before, "Draft generation must be read-only"
    assert all(row.outcome in ("Needs Review", "Evidence Missing")
               for row in model.worklist.rows)
    report = report_payload(model, ())
    assert report["risk"]["residual_score"] is None
    assert report["risk"]["approved_risk"] is False
    assert report["review_completion"]["vendor_approved"] is False


def test_m7_q1_negative_no_evidence_never_becomes_failure_or_approval(intake):
    model = build_assessment(intake)
    rows = {row.requirement_id: row for row in model.worklist.rows}
    assert rows["BCP-01"].outcome == "Evidence Missing"
    assert rows["ENC-01"].outcome == "Evidence Missing"
    report = report_payload(model, ())
    assert report["risk"]["approved_risk"] is False
    assert report["risk"]["residual_score"] is None
    assert report["review_completion"]["vendor_approved"] is False


def test_m7_q1_quality_case_ids_are_unique_and_two_domains_covered(intake):
    cases = _cases(intake)
    assert len(cases) == 7
    assert len({case.case_id for case in cases}) == len(cases)
    assert {case.requirement_id for case in cases} == {"ENC-01", "BCP-01"}

def _policy_variant(intake, **assurance):
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "m7-q1-stricter"
    definition["assurance"].update(assurance)
    return replace(intake, methodology=OrganizationMethodology.from_dict(definition))


def test_m7_q1_saved_tls_threshold_changes_material_question(intake):
    original = tls(intake, "threshold-tls.txt", kind="configuration",
                   body="Primary listener 443: TLS 1.2 is enabled.")
    baseline = draft_followup(build_assessment(intake, (original,)), "ENC-01")
    strict = _policy_variant(intake, tls_minimum_version=13)
    changed = draft_followup(build_assessment(strict, (original,)), "ENC-01")
    assert "enabled_version" not in baseline["dimensions"]
    assert "enabled_version" in changed["dimensions"]
    assert "minimum TLS 1.3" in changed["question"]
    assert changed["threshold"] != baseline["threshold"]
    assert changed["fingerprint"] != baseline["fingerprint"]
    _assert_source_bound(changed, (original,))


def test_m7_q1_saved_dr_rto_threshold_changes_material_question(intake):
    original = recovery(intake, body="Recovery exercise completed.\\n"
        "Achieved RTO 210 minutes and RPO 5 minutes.")
    baseline = draft_followup(build_assessment(intake, (original,)), "BCP-01")
    strict = _policy_variant(intake, rto_minutes=120)
    changed = draft_followup(build_assessment(strict, (original,)), "BCP-01")
    assert "achieved_rto_minutes" not in baseline["dimensions"]
    assert "achieved_rto_minutes" in changed["dimensions"]
    assert "120 minutes" in changed["question"]
    assert changed["threshold"] != baseline["threshold"]
    assert changed["fingerprint"] != baseline["fingerprint"]
    _assert_source_bound(changed, (original,))


@pytest.mark.parametrize("ineligible", ("stale", "wrong_service"))
def test_m7_q1_ineligible_dr_source_cannot_narrow_to_coverage_only(intake, ineligible):
    if ineligible == "stale":
        original = recovery(intake, observed=intake.as_of - timedelta(days=900))
    else:
        original = recovery(intake, service="Unrelated Synthetic Service")
    model = build_assessment(intake, (original,))
    draft = draft_followup(model, "BCP-01")
    assert draft is not None
    assert draft["dimensions"] != ["scope_complete"]
    assert "completed" in draft["dimensions"] or "source_context" in draft["dimensions"]
    assert draft["uncertainties"]
    assert not any(fact.confirmed for row in model.worklist.rows
                   for fact in row.review.facts)
    _assert_source_bound(draft, (original,))

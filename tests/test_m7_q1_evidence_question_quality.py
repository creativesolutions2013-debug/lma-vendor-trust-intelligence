"""M7-Q1 synthetic evidence-to-question regression gate.

This is an authored quality contract, not independent human adjudication or
real-world accuracy measurement. It reuses the current M7 assessment path and
existing M5C/M6 study methodology without changing their source artifacts.
"""
from dataclasses import dataclass
from datetime import date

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
    segments = {
        (item.evidence.document.filename, item.evidence.fingerprint, part.location): part.text
        for item in uploads for part in item.evidence.document.segments
    }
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
    assert all(row.outcome in ("Needs Review", "Evidence Missing")
               for row in model.worklist.rows)
    report = report_payload(model, ())
    assert report["risk"]["approved_risk"] is False
    assert report["risk"]["residual_score"] is None
    assert report["review_completion"]["vendor_approved"] is False


def test_m7_q1_quality_case_ids_are_unique_and_two_domains_covered(intake):
    cases = _cases(intake)
    assert len(cases) == 7
    assert len({case.case_id for case in cases}) == len(cases)
    assert {case.requirement_id for case in cases} == {"ENC-01", "BCP-01"}

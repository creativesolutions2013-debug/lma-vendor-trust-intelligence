"""Independent synthetic challenges for parser limits and vendor request boundaries."""
from datetime import date, timedelta

import pytest

from src.focused_followup import draft_followup, record_followup
from src.guided_assessment_demo import report_payload
from src.organization_methodology import OrganizationMethodology, default_definition
from src.synthetic_analyst_workspace import _render_threshold_evaluation
from src.upload_assessment import Intake, build_assessment, read_upload


@pytest.fixture
def intake():
    policy = OrganizationMethodology.from_dict(default_definition())
    return Intake("independent-pr70-followup", "Synthetic Challenger", "Synthetic reporting",
        "Independent assurance challenge", as_of=date(2026, 11, 29),
        organization_id=policy.definition["organization_id"], methodology=policy)


def recovery(intake, name, observed, rto, rpo=5, *, title="DR exercise results", extra=""):
    content = (f"{title}\nService: {intake.service}\nEnvironment: production\n"
               f"Observation date: {observed}\nRecovery exercise completed.\n"
               f"Achieved RTO {rto} minutes and RPO {rpo} minutes.\n{extra}").encode()
    return read_upload(intake, name, content, ("BCP-01",), kind="test", observed_on=observed)


@pytest.mark.parametrize("title", ["Operational notes", "DR exercise results"])
@pytest.mark.parametrize("budget", ["facts", "context", "line_characters"])
def test_bounded_extraction_requires_manual_original_review_not_duplicate_vendor_evidence(intake, title, budget):
    claims = "Recovery exercise completed.\nAchieved RTO 30 minutes and RPO 5 minutes."
    if budget == "facts":
        claims = "\n".join(f"Achieved RTO {n} minutes." for n in range(1, 131))
    elif budget == "context":
        claims = (f"Service: {intake.service}\n" * 130) + claims
    else:
        claims = ("Long supporting notes " * 110) + "\n" + claims
    content = (f"{title}\nService: {intake.service}\nEnvironment: production\n"
               f"Observation date: {intake.as_of}\n{claims}\n").encode()
    original = read_upload(intake, "complete-original.txt", content, ("BCP-01",),
                           kind="test", observed_on=intake.as_of)
    model = build_assessment(intake, (original,))
    before = report_payload(model, ())
    evaluation = next(item for item in model.customer_context["evaluations"]
                      if item["requirement_id"] == "BCP-01")
    assert any("incomplete:" in issue for source in evaluation["sources"]
               for issue in source["uncertainties"])
    assert original.evidence.source.content == content
    assert not any(fact["eligible_for_preview"] for fact in evaluation["facts"])

    draft = draft_followup(model, "BCP-01")
    assert draft["action"] == "analyst_source_validation"
    assert draft["dimensions"] == ["source_context"]
    assert "already supplied original" in draft["question"]
    assert "actual information gap" in draft["question"]
    with pytest.raises(ValueError, match="with an analyst"):
        record_followup(model, (), "BCP-01", draft_fingerprint=draft["fingerprint"],
            rationale="The parser budget does not establish missing vendor evidence.",
            confirms_insufficiency=True, recorded_at="2026-11-29T12:00:00+00:00")
    row = next(item for item in before["requirements"] if item["requirement_id"] == "BCP-01")
    html = _render_threshold_evaluation(row, evaluation, draft, None, "synthetic-csrf", 1, {})
    assert "Analyst source validation (not a vendor question)" in html
    assert 'id="focused-BCP-01"' not in html
    assert report_payload(model, ()) == before
    assert before["risk"]["approved_risk"] is False
    assert before["risk"]["residual_score"] is None
    assert before["review_completion"]["vendor_approved"] is False


def test_differing_dated_supporting_metrics_need_analyst_binding_before_vendor_correction(intake):
    first = recovery(intake, "october.txt", intake.as_of - timedelta(days=30), 30, 5)
    second = recovery(intake, "november.txt", intake.as_of, 35, 6)
    model = build_assessment(intake, (first, second))
    before = report_payload(model, ())
    evaluation = next(item for item in model.customer_context["evaluations"]
                      if item["requirement_id"] == "BCP-01")
    assert evaluation["preview"]["conflicts"]  # Preserve the cautious comparison for analyst inspection.
    draft = draft_followup(model, "BCP-01")
    assert draft["action"] == "analyst_source_validation"
    assert draft["dimensions"] == ["exercise_binding"]
    assert "alone do not establish a contradiction" in draft["question"]
    assert {citation["filename"] for citation in draft["citations"]} == {"october.txt", "november.txt"}
    with pytest.raises(ValueError, match="with an analyst"):
        record_followup(model, (), "BCP-01", draft_fingerprint=draft["fingerprint"],
            rationale="Different dated metrics are not established contradictions.",
            confirms_insufficiency=True, recorded_at="2026-11-29T12:00:00+00:00")
    assert report_payload(model, ()) == before


@pytest.mark.parametrize("same_date,adverse,extra", [
    (True, False, ""),
    (False, True, ""),
    (False, False, "Identity service was excluded from the exercise."),
    (False, False, "Achieved RTO 31 minutes."),
])
def test_possible_same_exercise_contradictions_and_adverse_results_keep_vendor_triage(intake, same_date, adverse, extra):
    first = recovery(intake, "first.txt", intake.as_of if same_date else intake.as_of - timedelta(days=30),
                     30, extra=extra)
    second = recovery(intake, "second.txt", intake.as_of, 300 if adverse else 35)
    model = build_assessment(intake, (first, second))
    draft = draft_followup(model, "BCP-01")
    assert draft["action"] == "vendor_followup"
    assert draft["dimensions"] == ["conflicting_sources"]


def test_untyped_source_validation_stays_ahead_of_dated_metric_binding(intake):
    first = recovery(intake, "first.txt", intake.as_of - timedelta(days=30), 30)
    second = recovery(intake, "second.txt", intake.as_of, 35)
    untyped = recovery(intake, "untyped.txt", intake.as_of, 310, title="Operational notes")
    draft = draft_followup(build_assessment(intake, (first, second, untyped)), "BCP-01")
    assert draft["action"] == "analyst_source_validation"
    assert draft["dimensions"] == ["source_kind"]


@pytest.mark.parametrize("requirement", ["ENC-01", "BCP-01"])
@pytest.mark.parametrize("adverse_first", [False, True])
def test_unrelated_parser_limit_preserves_eligible_adverse_triage(intake, requirement, adverse_first):
    if requirement == "ENC-01":
        title, kind = "Configuration export", "configuration"
        adverse_quote = "Alternate listener 9443: TLS 1.1 is enabled."
        benign_quote = "Primary listener 443: TLS 1.2 is enabled."
        observed, threshold = "TLS 1.1", "minimum TLS 1.2"
    else:
        title, kind = "DR exercise results", "test"
        adverse_quote, benign_quote = "Achieved RTO 900 minutes.", "Achieved RTO 30 minutes."
        observed, threshold = "RTO 900 minutes", "maximum 240 minutes"

    def source(name, body):
        content = (f"{title}\nService: {intake.service}\nEnvironment: production\n"
                   f"Observation date: {intake.as_of}\n{body}\n").encode()
        return read_upload(intake, name, content, (requirement,), kind=kind, observed_on=intake.as_of)

    adverse = source("eligible-adverse.txt", adverse_quote)
    incomplete = source("complete-large-original.txt", "\n".join(benign_quote for _ in range(130)))
    uploads = (adverse, incomplete) if adverse_first else (incomplete, adverse)
    model = build_assessment(intake, uploads)
    before = report_payload(model, ())
    evaluation = next(item for item in model.customer_context["evaluations"]
                      if item["requirement_id"] == requirement)
    assert any("incomplete:" in issue for source_record in evaluation["sources"]
               for issue in source_record["uncertainties"])
    assert any(fact["filename"] == "eligible-adverse.txt" and fact["eligible_for_preview"]
               and fact["direction"] == "adverse" for fact in evaluation["facts"])
    draft = draft_followup(model, requirement)
    assert draft["action"] == "analyst_source_validation"
    assert draft["dimensions"] == ["source_context"]
    leading = draft["question"].split("Review the full already supplied original", 1)[0]
    assert leading.startswith("First triage")
    assert observed in leading and threshold in leading
    assert draft["citations"][0]["filename"] == "eligible-adverse.txt"
    assert draft["citations"][0]["quote"] == adverse_quote
    with pytest.raises(ValueError, match="with an analyst"):
        record_followup(model, (), requirement, draft_fingerprint=draft["fingerprint"],
            rationale="An unrelated parser limit cannot suppress an eligible adverse source.",
            confirms_insufficiency=True, recorded_at="2026-11-29T12:00:00+00:00")
    assert report_payload(model, ()) == before

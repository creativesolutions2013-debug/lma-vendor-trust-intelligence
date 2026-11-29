"""Synthetic durable meaning review; no technical/control/risk approval."""
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256

import pytest

from src.captured_interpretation_review import (
    HELPER_VERSION, MAX_RECORDS, apply_review_overlay, interpretation_history,
    interpretation_view, record_interpretation, validate_interpretation,
)
from src.control_assurance import Observation, observation_fingerprint
from src.evidence_source_validation import _digest
from src.focused_followup import draft_followup
from src.guided_assessment_demo import report_payload, row_fingerprint
from src.organization_methodology import OrganizationMethodology, default_definition
from src.upload_assessment import Intake, build_assessment, read_upload


NOW = date(2026, 11, 29)
STAMP = "2026-11-29T12:00:00+00:00"
ACTOR = {"issuer": "https://synthetic.invalid", "subject": "synthetic-reviewer", "role": "Analyst"}


@pytest.fixture
def intake():
    policy = OrganizationMethodology.from_dict(default_definition())
    return Intake("meaning-synthetic", "Synthetic vendor", "Synthetic analytics", "Synthetic reporting",
        as_of=NOW, organization_id=policy.definition["organization_id"], methodology=policy)


def source(intake, *, rid="BCP-01", body=None, name="exercise.txt", kind="test", observed=None,
           source_service=None, source_environment=None, header=None):
    observed = observed or intake.as_of
    header = header or ("DR exercise results" if rid == "BCP-01" and kind == "test" else
                       "TLS scan results" if kind == "test" else "Configuration export")
    body = body or ("Recovery exercise completed.\nAchieved RTO 30 minutes and RPO 5 minutes." if rid == "BCP-01"
                    else "Primary listener 443: TLS 1.2 is enabled.")
    content = (f"{header}\nService: {source_service or intake.service}\n"
               f"Environment: {source_environment or intake.environment}\nObservation date: {observed}\n{body}\n").encode()
    return read_upload(intake, name, content, (rid,), kind=kind, observed_on=observed)


def candidate(model, records=(), rid="BCP-01", dimension="achieved_rto_minutes"):
    return next(item for item in interpretation_view(model, records, rid) if item["dimension"] == dimension)


def record(model, records=(), *, rid="BCP-01", dimension="achieved_rto_minutes", decision="supported", **changes):
    item = candidate(model, records, rid, dimension)
    values = dict(bundle_fingerprint=item["bundle_fingerprint"], fact_id=item["fact_id"],
        fact_fingerprint=item["fact_fingerprint"], decision=decision,
        confirms_meaning=decision == "supported", rationale="I inspected the complete quoted source and this individual meaning.",
        actor=ACTOR, recorded_at=STAMP)
    values.update(changes)
    return record_interpretation(model, records, rid, **values)


def no_assurance(model):
    assert all(row.outcome in ("Needs Review", "Evidence Missing") for row in model.worklist.rows)
    assert all(not fact.confirmed for row in model.worklist.rows for fact in row.review.facts)
    assert all(link.case.evaluator is None for link in model.scenario.assurance_links)
    report = report_payload(model, ())
    assert report["risk"]["residual_score"] is None and report["risk"]["approved_risk"] is False
    assert report["review_completion"]["vendor_approved"] is False


def rehash(record):
    record["record_fingerprint"] = _digest({key: value for key, value in record.items() if key != "record_fingerprint"})
    return record


def test_one_dr_meaning_retains_exact_original_context_actor_and_other_unreviewed_candidates(intake):
    upload = source(intake)
    model = build_assessment(intake, (upload,))
    before = report_payload(model, ())
    item = candidate(model)
    assert item["confirmation_allowed"] and item["direction"] == "review"
    saved = record(model)
    assert saved["action"] == "meaning" and saved["decision"] == "supported"
    assert saved["actor"] == ACTOR and saved["recorded_at"] == STAMP and saved["record_index"] == 0
    assert saved["candidate"]["content_sha256"] == sha256(upload.evidence.source.content).hexdigest()
    assert saved["candidate"]["source_fingerprint"] == upload.evidence.fingerprint
    assert any(saved["candidate"]["quote"] in part.text and saved["candidate"]["location"] == part.location
               for part in upload.evidence.document.segments)
    assert saved["context"]["policy_version"] == intake.methodology.definition["version"]
    assert saved["context"]["threshold"] == item["threshold"]
    views = interpretation_view(model, [saved])
    assert sum(view["status"] == "Confirmed meaning" for view in views) == 1
    assert any(view["dimension"] == "achieved_rpo_minutes" and view["status"] == "Unreviewed" for view in views)
    assert report_payload(model, ()) == before
    no_assurance(model)


def test_tls_qualified_meaning_and_adverse_meaning_use_separate_native_actions(intake):
    healthy = source(intake, rid="ENC-01", kind="configuration", name="tls.txt")
    model = build_assessment(intake, (healthy,))
    item = candidate(model, rid="ENC-01", dimension="enabled_version")
    assert item["subject"] == "primary listener 443"
    assert item["subject"] != next(f.proposal.subject for row in model.worklist.rows
        if row.requirement_id == "ENC-01" for f in row.review.facts)
    saved = record(model, rid="ENC-01", dimension="enabled_version")
    assert saved["action"] == "meaning" and not item["adverse"]
    weak = source(intake, rid="ENC-01", kind="configuration", name="weak.txt",
        body="Alternate production listener 9443: TLS 1.1 is enabled.")
    adverse_model = build_assessment(intake, (weak,))
    adverse = candidate(adverse_model, rid="ENC-01", dimension="enabled_version")
    assert adverse["adverse"] and adverse["confirmation_allowed"]
    assert adverse["subject"] == "alternate production listener 9443"
    exception = record(adverse_model, rid="ENC-01", dimension="enabled_version")
    assert exception["action"] == "exception"
    assert candidate(adverse_model, [exception], "ENC-01", "enabled_version")["status"] == "Confirmed adverse meaning"
    no_assurance(model)
    no_assurance(adverse_model)


@pytest.mark.parametrize("changes", [
    {"observed": NOW - timedelta(days=900)}, {"source_service": "Other service"},
    {"source_environment": "test"}, {"header": "Recovery plan"},
])
def test_extraction_source_discrepancies_block_confirmation_but_allow_individual_challenge(intake, changes):
    model = build_assessment(intake, (source(intake, **changes),))
    item = interpretation_view(model)[0]
    assert item["confirmation_allowed"] is False and item["blocking_reasons"]
    with pytest.raises(ValueError, match="eligible"):
        record(model, dimension=item["dimension"])
    challenged = record(model, dimension=item["dimension"], decision="ambiguous")
    assert challenged["action"] == "challenge"
    assert challenged["context"]["uncertainties"] or challenged["context"]["blocking_reasons"]
    assert interpretation_history(model, [challenged])[0]["status"] == "Current"
    no_assurance(model)


@pytest.mark.parametrize("body", [
    "Listener 443: TLS 1.2 is enabled on primary listeners.",
    "Primary listener 443: TLS 1.2 is enabled; Alternate listener 443: TLS 1.0 and TLS 1.1 are disabled.",
])
def test_ambiguous_tls_endpoint_scope_cannot_be_confirmed_from_normalized_subject(intake, body):
    model = build_assessment(intake, (source(intake, rid="ENC-01", kind="configuration", name="tls.txt", body=body),))
    items = interpretation_view(model, requirement_id="ENC-01")
    assert items and all(not item["confirmation_allowed"] for item in items)
    assert any("Endpoint identity" in reason for item in items for reason in item["blocking_reasons"])
    saved = record(model, rid="ENC-01", dimension=items[0]["dimension"], decision="unsupported")
    assert interpretation_history(model, [saved])[0]["status"] == "Current"


def test_multiple_exercises_in_one_original_cannot_acquire_combined_meaning_confirmation(intake):
    upload = source(intake, body="Exercise Alpha\nRecovery exercise completed.\nAchieved RTO 30 minutes.\n"
        "Exercise Beta\nAchieved RPO 5 minutes.")
    model = build_assessment(intake, (upload,))
    items = interpretation_view(model)
    assert items and all(not item["confirmation_allowed"] for item in items)
    assert all(any("Multiple exercise" in reason for reason in item["blocking_reasons"]) for item in items)
    with pytest.raises(ValueError):
        record(model)
    no_assurance(model)


def test_current_challenge_does_not_self_stale_and_cannot_be_reset_for_reconfirmation(intake):
    model = build_assessment(intake, (source(intake),))
    original = candidate(model)
    challenged = record(model, decision="unsupported")
    overlaid = apply_review_overlay(model, [challenged])
    current = candidate(overlaid, [challenged])
    assert current["bundle_fingerprint"] == original["bundle_fingerprint"]
    assert current["status"] == "Challenged unsupported" and not current["confirmation_allowed"]
    assert any("Analyst interpretation unsupported" in reason for reason in current["blocking_reasons"])
    with pytest.raises(ValueError, match="semantic confirmation"):
        record(overlaid, [challenged])
    assert overlaid.customer_context["interpretation_reviews"][0]["challenged_fact_ids"] == [original["fact_id"]]
    assert "interpretation_reviews" not in model.customer_context
    no_assurance(overlaid)


def test_same_clock_supersession_and_requirement_specific_overlay(intake):
    tls = source(intake, rid="ENC-01", name="tls.txt", kind="configuration")
    model = build_assessment(intake, (tls, source(intake)))
    supported = record(model)
    first = apply_review_overlay(model, [supported])
    challenged = record(model, [supported], decision="ambiguous")
    second = apply_review_overlay(model, [supported, challenged])
    assert supported["recorded_at"] == challenged["recorded_at"]
    assert supported["record_fingerprint"] != challenged["record_fingerprint"]
    assert [item["status"] for item in interpretation_history(model, [supported, challenged])] == ["Superseded", "Current"]
    assert first.customer_context["interpretation_reviews"][0]["review_fingerprint"] != second.customer_context["interpretation_reviews"][0]["review_fingerprint"]
    assert [entry["requirement_id"] for entry in second.customer_context["interpretation_reviews"]] == ["BCP-01"]
    assert apply_review_overlay(model, []) is model


def test_meaning_overlay_stales_only_affected_row_and_challenge_requires_cited_reconciliation(intake):
    tls = source(intake, rid="ENC-01", name="tls.txt", kind="configuration")
    exercise = source(intake)
    model = build_assessment(intake, (tls, exercise))
    before = {row.requirement_id: row_fingerprint(model, row) for row in model.worklist.rows}
    supported = record(model)
    meaning_model = apply_review_overlay(model, [supported])
    after = {row.requirement_id: row_fingerprint(meaning_model, row) for row in meaning_model.worklist.rows}
    assert after["BCP-01"] != before["BCP-01"]
    assert all(after[rid] == fingerprint for rid, fingerprint in before.items() if rid != "BCP-01")
    challenged = record(meaning_model, [supported], decision="unsupported")
    disputed_model = apply_review_overlay(meaning_model, [supported, challenged])
    draft = draft_followup(disputed_model, "BCP-01")
    assert draft["dimensions"] == ["interpretation_review"] and "Reconcile" in draft["question"]
    assert any(citation["quote"] == challenged["candidate"]["quote"] for citation in draft["citations"])
    assert candidate(disputed_model, [supported, challenged])["bundle_fingerprint"] == supported["bundle_fingerprint"]
    no_assurance(disputed_model)


def test_forged_supported_record_after_challenge_cannot_bypass_native_history_replay(intake):
    model = build_assessment(intake, (source(intake),))
    supported = record(model)
    challenged = record(model, decision="unsupported")
    forged = deepcopy(supported)
    forged["record_index"] = 1
    forged = rehash(forged)
    assert validate_interpretation(forged) == forged
    with pytest.raises(ValueError, match="semantic confirmation"):
        interpretation_view(model, [challenged, forged])


def test_changed_source_policy_date_and_helper_invalidate_current_review_preserving_history_context(intake):
    upload = source(intake)
    model = build_assessment(intake, (upload,))
    saved = record(model)
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "2026.2"
    definition["assurance"]["rto_minutes"] = 60
    new_policy = replace(intake, methodology=OrganizationMethodology.from_dict(definition))
    changed_models = [build_assessment(new_policy, (upload,)),
        build_assessment(replace(intake, as_of=NOW + timedelta(days=1)), (upload,)),
        build_assessment(intake, (source(intake, body="Recovery exercise completed.\nAchieved RTO 45 minutes and RPO 5 minutes."),))]
    for changed in changed_models:
        history = interpretation_history(changed, [saved])
        assert history[0]["status"] == "Stale context"
        assert history[0]["context"] == saved["context"]
        assert all(item["status"] == "Unreviewed" for item in interpretation_view(changed, [saved]))
    old = deepcopy(saved)
    old["helper_version"] = "historical-helper-0"
    old = rehash(old)
    assert validate_interpretation(old) == old
    assert interpretation_history(model, [old])[0]["status"] == "Stale context"


def test_latest_requirement_context_gate_prevents_older_bundle_revival_after_new_judgment(intake):
    upload = source(intake)
    original = build_assessment(intake, (upload,))
    first = record(original)
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "2026.2"
    changed_intake = replace(intake, methodology=OrganizationMethodology.from_dict(definition))
    changed = build_assessment(changed_intake, (upload,))
    assert candidate(changed, [first])["status"] == "Unreviewed"
    # Exact context may be reused if nothing was judged in the intervening bundle.
    assert candidate(original, [first])["status"] == "Confirmed meaning"
    second = record(changed, [first])
    assert candidate(original, [first, second])["status"] == "Unreviewed"
    assert all(item["status"] == "Stale context" for item in interpretation_history(original, [first, second]))


def test_a_b_a_partial_rereview_does_not_revive_older_compatible_fact_confirmations(intake):
    upload = source(intake)
    original = build_assessment(intake, (upload,))
    first = record(original)
    second = record(original, [first], dimension="achieved_rpo_minutes")
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "2026.2"
    other = build_assessment(replace(intake, methodology=OrganizationMethodology.from_dict(definition)), (upload,))
    intervening = record(other, [first, second])
    completion = record(original, [first, second, intervening], dimension="completed")
    history = [first, second, intervening, completion]
    views = {item["dimension"]: item for item in interpretation_view(original, history)}
    assert views["completed"]["status"] == "Confirmed meaning"
    assert views["achieved_rto_minutes"]["status"] == views["achieved_rpo_minutes"]["status"] == "Unreviewed"
    assert [item["status"] for item in interpretation_history(original, history)] == [
        "Stale context", "Stale context", "Stale context", "Current"]


def test_new_context_requires_new_judgment_and_does_not_replay_a_prior_context_challenge(intake):
    upload = source(intake)
    original = build_assessment(intake, (upload,))
    challenge = record(original, decision="unsupported")
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "2026.2"
    other = build_assessment(replace(intake, methodology=OrganizationMethodology.from_dict(definition)), (upload,))
    intervening = record(other, [challenge])
    assert candidate(original, [challenge, intervening])["status"] == "Unreviewed"
    fresh = record(original, [challenge, intervening])
    assert candidate(original, [challenge, intervening, fresh])["status"] == "Confirmed meaning"
    assert interpretation_history(original, [challenge, intervening, fresh])[0]["status"] == "Stale context"


def test_identical_sources_and_policy_in_sibling_assessment_cannot_reuse_review_bundle(intake):
    upload = source(intake)
    model = build_assessment(intake, (upload,))
    saved = record(model)
    sibling = build_assessment(replace(intake, assessment_id="other-synthetic-assessment"), (upload,))
    assert candidate(sibling)["fact_fingerprint"] == saved["candidate"]["fact_fingerprint"]
    assert candidate(sibling)["bundle_fingerprint"] != saved["bundle_fingerprint"]
    assert interpretation_history(sibling, [saved])[0]["status"] == "Stale context"
    with pytest.raises(ValueError, match="bundle changed"):
        record(sibling, bundle_fingerprint=saved["bundle_fingerprint"])


@pytest.mark.parametrize("stamp", ["2026-11-28T12:00:00+00:00", "2026-11-30T12:00:00+00:00"])
def test_native_review_date_guard_denies_future_or_pre_capture_timestamp(intake, stamp):
    model = build_assessment(intake, (source(intake),))
    with pytest.raises(ValueError, match="current named analyst"):
        record(model, recorded_at=stamp)


@pytest.mark.parametrize("changes", [{"confirms_meaning": False}, {"confirms_meaning": "yes"},
    {"bundle_fingerprint": "0" * 64}, {"fact_fingerprint": "0" * 64},
    {"recorded_at": "2026-11-29T12:00:00"}, {"decision": "bundle"},
    {"actor": {**ACTOR, "organization_id": 999}}, {"rationale": ""}])
def test_malformed_or_stale_review_does_not_mutate_model_or_record_history(intake, changes):
    model = build_assessment(intake, (source(intake),))
    before = report_payload(model, ())
    with pytest.raises(ValueError):
        record(model, **changes)
    assert report_payload(model, ()) == before


@pytest.mark.parametrize("field,value", [("schema_version", True), ("record_index", True), ("record_index", 16),
    ("confirms_meaning", "true"), ("action", "bundle"), ("actor", {**ACTOR, "role": ""}),
    ("candidate", {}), ("context", {}), ("unsupported_field", "bad")])
def test_strict_record_validation_checks_types_and_keys_even_after_rehash(intake, field, value):
    model = build_assessment(intake, (source(intake),))
    saved = record(model)
    changed = rehash({**saved, field: value})
    with pytest.raises(ValueError):
        validate_interpretation(changed)


def test_forged_exact_quote_or_original_hash_fails_fresh_native_reconstruction(intake):
    model = build_assessment(intake, (source(intake),))
    saved = record(model)
    for field, value in (("quote", "Invented source statement"), ("content_sha256", "0" * 64)):
        changed = deepcopy(saved)
        changed["candidate"][field] = value
        observation = Observation(**{key: changed["candidate"][key] for key in Observation.__dataclass_fields__})
        changed["candidate"]["fact_fingerprint"] = observation_fingerprint(observation)
        changed = rehash(changed)
        assert validate_interpretation(changed) == changed  # Structure is not source authority.
        with pytest.raises(ValueError, match="exact source/context"):
            interpretation_view(model, [changed])


def test_capacity_order_replay_and_returned_record_detachment(intake):
    model = build_assessment(intake, (source(intake),))
    history = []
    for _ in range(MAX_RECORDS):
        history.append(record(model, history))
    with pytest.raises(ValueError, match="full"):
        record(model, history)
    with pytest.raises(ValueError, match="ordinals"):
        interpretation_view(model, list(reversed(history)))
    with pytest.raises(ValueError, match="ordinals"):
        interpretation_view(model, [history[0], history[0]])
    detached = validate_interpretation(history[0])
    detached["actor"]["subject"] = "other"
    assert history[0]["actor"] == ACTOR


def test_copied_preview_cannot_override_extractor_eligibility(intake):
    model = build_assessment(intake, (source(intake, source_service="Other service"),))
    context = deepcopy(model.customer_context)
    for evaluation in context["evaluations"]:
        for fact in evaluation["facts"]:
            fact["eligible_for_preview"] = True
            fact["uncertainties"] = []
    changed = replace(model, customer_context=context)
    assert all(not item["confirmation_allowed"] for item in interpretation_view(changed))
    with pytest.raises(ValueError, match="eligible"):
        record(changed)


def test_unsupported_family_has_no_invented_meaning_evaluator(intake):
    model = build_assessment(intake)
    assert interpretation_view(model, requirement_id="IAM-01") == []
    assert interpretation_view(model) == []
    assert interpretation_view(object()) == []
    no_assurance(model)

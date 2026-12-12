"""Synthetic one-question drafting and source-bound human request currentness."""
from copy import deepcopy
from dataclasses import replace
from datetime import date, timedelta

import pytest

from src.evidence_source_validation import _digest
from src.focused_followup import (
    GENERATOR_VERSION, current_followup, draft_followup, followup_history,
    record_followup, validate_followup, stale_active_followup_requirements,
)
from src.guided_assessment_demo import active_actions, record_action, report_payload
from src.organization_methodology import OrganizationMethodology, default_definition
from src.upload_assessment import Intake, build_assessment, read_upload


NOW = date(2026, 11, 29)
STAMP = "2026-11-29T12:00:00+00:00"


@pytest.fixture
def intake():
    policy = OrganizationMethodology.from_dict(default_definition())
    return Intake("focused-synthetic", "Synthetic vendor", "Synthetic analytics", "Synthetic reporting",
        as_of=NOW, organization_id=policy.definition["organization_id"], methodology=policy)


def source(intake, name, body, *, kind="test", rid="BCP-01", observed=None, service=None):
    observed = observed or intake.as_of
    header = {"test": "DR exercise results" if rid == "BCP-01" else "TLS scan results",
              "configuration": "Configuration export", "policy": "Recovery plan"}[kind]
    content = (f"{header}\nService: {service or intake.service}\nEnvironment: {intake.environment}\n"
               f"Observation date: {observed}\n{body}\n").encode()
    return read_upload(intake, name, content, (rid,), kind=kind, observed_on=observed)


def recovery(intake, name="exercise.txt", body=None, **kwargs):
    return source(intake, name, body or "Recovery exercise completed.\nAchieved RTO 30 minutes and RPO 5 minutes.", **kwargs)


def tls(intake, name, *, kind, body=None):
    return source(intake, name, body or "Primary listener 443: TLS 1.2 is enabled.\n"
        "Primary listener 443: TLS 1.0 and TLS 1.1 are disabled.", kind=kind, rid="ENC-01")


def request(model, actions=(), rid="BCP-01", rationale="I reviewed these originals and need the missing scope."):
    draft = draft_followup(model, rid)
    return record_followup(model, actions, rid, draft_fingerprint=draft["fingerprint"],
        rationale=rationale, confirms_insufficiency=True, recorded_at=STAMP)


def test_stale_active_question_requires_review_until_replaced_or_sources_change(intake):
    model, actions, record = request(build_assessment(intake, (recovery(intake),)))
    assert not stale_active_followup_requirements(model, actions, (record,))
    old = dict(record, generator_version='M7-focused-followup-2')
    old['request_fingerprint'] = _digest({key: value for key, value in old.items() if key != 'request_fingerprint'})
    assert actions[-1] in active_actions(model, actions)
    assert stale_active_followup_requirements(model, actions, (old,)) == {'BCP-01'}
    reviewed = record_action(model, actions, 'BCP-01', 'Challenge', 'I re-reviewed the changed question.')
    assert not stale_active_followup_requirements(model, reviewed, (old,))
    changed = build_assessment(intake, (recovery(intake, name='new-exercise.txt'),))
    assert not stale_active_followup_requirements(changed, actions, (old,))


def no_approval(model, actions=()):
    assert all(row.outcome in ("Needs Review", "Evidence Missing") for row in model.worklist.rows)
    assert all(not fact.confirmed for row in model.worklist.rows for fact in row.review.facts)
    report = report_payload(model, actions)
    assert report["risk"]["residual_score"] is None and report["risk"]["approved_risk"] is False
    assert report["review_completion"]["vendor_approved"] is False


def test_completed_same_exercise_metrics_propose_only_scope_and_exact_citations(intake):
    original = recovery(intake)
    model = build_assessment(intake, (original,))
    before = report_payload(model, ())
    draft = draft_followup(model, "BCP-01")
    assert draft["dimensions"] == ["scope_complete"]
    assert "tested service/dependency inventory" in draft["question"]
    assert "provide achieved RTO" not in draft["question"]
    assert draft["policy_version"] == intake.methodology.definition["version"]
    assert draft["citations"] and all(c["confirmed"] is False for c in draft["citations"])
    for citation in draft["citations"]:
        assert citation["source_fingerprint"] == original.evidence.fingerprint
        assert any(citation["location"] == segment.location and citation["quote"] in segment.text
                   for segment in original.evidence.document.segments)
    assert report_payload(model, ()) == before
    no_approval(model)


def test_tls_same_endpoint_configuration_and_scan_do_not_repeat_documented_protocols(intake):
    config = tls(intake, "config.txt", kind="configuration")
    scan = tls(intake, "scan.txt", kind="test")
    model = build_assessment(intake, (config, scan))
    draft = draft_followup(model, "ENC-01")
    assert draft["dimensions"] == ["endpoint_scope"]
    assert "endpoint inventory" in draft["question"]
    assert "remaining endpoints" in draft["question"]
    assert "protocol-rejection" not in draft["question"]
    no_approval(model)


@pytest.mark.parametrize("scan_label", ["Alternate ", ""])
def test_tls_primary_and_alternate_same_port_cannot_supply_each_other_proof(intake, scan_label):
    config = tls(intake, "config.txt", kind="configuration")
    scan = tls(intake, "scan.txt", kind="test", body=f"{scan_label}listener 443: TLS 1.2 is enabled.\n"
        f"{scan_label}listener 443: TLS 1.0 and TLS 1.1 are disabled.")
    model = build_assessment(intake, (config, scan))
    draft = draft_followup(model, "ENC-01")
    assert "configuration" in draft["dimensions"] and "operating_test" in draft["dimensions"]
    assert f"configuration for {scan_label.lower()}listener 443" in draft["question"]
    assert "tests for primary listener 443" in draft["question"]
    assert {c["filename"] for c in draft["citations"]} == {"config.txt", "scan.txt"}
    no_approval(model)


def test_tls_different_qualified_endpoints_with_opposing_protocol_states_are_not_called_conflicting(intake):
    config = tls(intake, "config.txt", kind="configuration",
        body="Primary listener 443: TLS 1.1 is enabled.")
    scan = tls(intake, "scan.txt", kind="test",
        body="Alternate listener 443: TLS 1.1 is disabled.")
    model = build_assessment(intake, (config, scan))
    draft = draft_followup(model, "ENC-01")
    assert draft["dimensions"] == ["endpoint_binding"]
    assert "conflicting" not in draft["question"]
    assert {c["filename"] for c in draft["citations"]} == {"config.txt", "scan.txt"}
    no_approval(model)


@pytest.mark.parametrize("body", [
    "Primary listener 443: TLS 1.2 is enabled; Alternate listener 443: TLS 1.0 and TLS 1.1 are disabled.",
    "Alternate listener 443: TLS 1.2 is enabled; Primary listener 443: TLS 1.0 and TLS 1.1 are disabled.",
    "Primary alternate listener 443: TLS 1.2 is enabled; Primary alternate listener 443: TLS 1.0 and TLS 1.1 are disabled.",
])
def test_tls_ambiguous_same_line_endpoint_qualifiers_cannot_be_stitched(intake, body):
    config = tls(intake, "config.txt", kind="configuration", body=body)
    scan = tls(intake, "scan.txt", kind="test", body=body)
    model = build_assessment(intake, (config, scan))
    draft = draft_followup(model, "ENC-01")
    assert draft["dimensions"] == ["endpoint_binding"]
    assert "endpoint" in draft["question"] and "cited" in draft["question"]
    assert any(c["quote"] == body for c in draft["citations"])
    no_approval(model)


@pytest.mark.parametrize("config_label,scan_label", [("Alternate", "Alternate"),
    ("Primary production", "Production primary")])
def test_tls_same_explicitly_qualified_endpoint_can_still_narrow(intake, config_label, scan_label):
    def body(label):
        return f"{label} listener 443: TLS 1.2 is enabled.\n{label} listener 443: TLS 1.0 and TLS 1.1 are disabled."
    model = build_assessment(intake, (tls(intake, "config.txt", kind="configuration", body=body(config_label)),
        tls(intake, "scan.txt", kind="test", body=body(scan_label))))
    assert draft_followup(model, "ENC-01")["dimensions"] == ["endpoint_scope"]
    no_approval(model)


@pytest.mark.parametrize("minor,expected", [(1, ["enabled_version"]), (2, ["protocol_rejection", "endpoint_scope"])])
def test_single_explicit_port_statement_reuses_existing_qualified_identity(intake, minor, expected):
    body = f"Traffic on production gateway port 443 accepts TLS 1.{minor}."
    model = build_assessment(intake, (tls(intake, "config.txt", kind="configuration", body=body),
        tls(intake, "scan.txt", kind="test", body=body)))
    draft = draft_followup(model, "ENC-01")
    assert draft["dimensions"] == expected
    assert "production gateway port 443" in draft["question"]
    no_approval(model)


@pytest.mark.parametrize("kind,config_scope,scan_scope", [
    ("listener", "on primary listeners", "on alternate listeners"),
    ("listener", "on a primary listener", "on an alternate listener"),
    ("endpoint", "on the primary endpoints", "on the alternate endpoints"),
    ("endpoint", "on primary endpoint 443", "on alternate endpoint 443"),
    ("listener", "on primary production listeners", "on alternate production listeners"),
    ("listener", "on the primary production listener 443", "on the alternate production listener 443"),
    ("listener", "in production environment", "in the production environment"),
])
def test_postposed_tls_scope_abstains_before_combining_configuration_and_scan(intake, kind, config_scope, scan_scope):
    def body(scope):
        return f"{kind.title()} 443: TLS 1.2 is enabled {scope}.\n{kind.title()} 443: TLS 1.0 and TLS 1.1 are disabled {scope}."
    model = build_assessment(intake, (tls(intake, "config.txt", kind="configuration", body=body(config_scope)),
        tls(intake, "scan.txt", kind="test", body=body(scan_scope))))
    draft = draft_followup(model, "ENC-01")
    # Explicit suffix IDs already make the base candidate's endpoint association
    # ambiguous; those ineligible facts retain the generic evidence request.
    # Eligible no-ID suffixes must now also abstain from coverage-only narrowing.
    assert draft["dimensions"] == (["configuration", "operating_test", "endpoint_scope"]
        if config_scope.endswith("443") else ["endpoint_binding"])
    assert all(any(c["quote"] in segment.text for bound in model.documents for segment in bound.document.segments)
               for c in draft["citations"])
    no_approval(model)


def test_prefix_and_postposed_role_scope_cannot_be_assumed_to_identify_same_endpoint(intake):
    config = tls(intake, "config.txt", kind="configuration")
    scan = tls(intake, "scan.txt", kind="test", body="Listener 443: TLS 1.2 is enabled on primary listeners.\n"
        "Listener 443: TLS 1.0 and TLS 1.1 are disabled on primary listeners.")
    assert draft_followup(build_assessment(intake, (config, scan)), "ENC-01")["dimensions"] == ["endpoint_binding"]


def test_postposed_distinct_endpoint_states_are_not_called_a_same_endpoint_conflict(intake):
    config = tls(intake, "config.txt", kind="configuration", body="Listener 443: TLS 1.1 is enabled on primary listeners.")
    scan = tls(intake, "scan.txt", kind="test", body="Listener 443: TLS 1.1 is disabled on alternate listeners.")
    draft = draft_followup(build_assessment(intake, (config, scan)), "ENC-01")
    assert draft["dimensions"] == ["endpoint_binding"]
    assert "conflicting" not in draft["question"]


def test_tls_different_endpoints_or_source_kinds_cannot_supply_each_other_proof(intake):
    config = tls(intake, "config.txt", kind="configuration")
    scan = tls(intake, "scan.txt", kind="test", body="Alternate listener 9443: TLS 1.2 is enabled.\n"
        "Alternate listener 9443: TLS 1.0 and TLS 1.1 are disabled.")
    draft = draft_followup(build_assessment(intake, (config, scan)), "ENC-01")
    assert "configuration" in draft["dimensions"] and "operating_test" in draft["dimensions"]
    assert "configuration for alternate listener 9443" in draft["question"]
    assert "tests for primary listener 443" in draft["question"]


def test_tls_explicit_below_threshold_endpoint_is_cited_unconfirmed_concern(intake):
    upload = tls(intake, "weak.txt", kind="configuration",
        body="Alternate production listener 9443: TLS 1.1 is enabled.")
    model = build_assessment(intake, (upload,))
    draft = draft_followup(model, "ENC-01")
    assert draft["dimensions"] == ["enabled_version"]
    assert "listener 9443" in draft["question"] and "minimum TLS 1.2" in draft["question"]
    assert any("TLS 1.1 is enabled" in c["quote"] for c in draft["citations"])
    no_approval(model)


def test_stricter_saved_tls_threshold_changes_question_and_fingerprint(intake):
    original = tls(intake, "config.txt", kind="configuration")
    before = draft_followup(build_assessment(intake, (original,)), "ENC-01")
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "2026.2"
    definition["assurance"]["tls_minimum_version"] = 13
    changed = replace(intake, methodology=OrganizationMethodology.from_dict(definition))
    after = draft_followup(build_assessment(changed, (original,)), "ENC-01")
    assert "minimum TLS 1.3" in after["question"]
    assert after["dimensions"] == ["enabled_version"]
    assert after["fingerprint"] != before["fingerprint"]


def test_policy_only_requests_completed_operation_not_declared_targets(intake):
    upload = source(intake, "plan.txt", "Target RTO 30 minutes and target RPO 5 minutes.", kind="policy")
    model = build_assessment(intake, (upload,))
    draft = draft_followup(model, "BCP-01")
    assert "completed full-service recovery exercise" in draft["question"]
    assert "policy targets do not supply operating results" in draft["question"]
    assert "completed" in draft["dimensions"] and "achieved_rto_minutes" in draft["dimensions"]
    no_approval(model)


def test_retained_policy_or_stale_source_does_not_hide_sound_current_exercise(intake):
    old = recovery(intake, name="old.txt", observed=intake.as_of - timedelta(days=900))
    plan = source(intake, "plan.txt", "Target RTO 30 minutes and RPO 5 minutes.", kind="policy")
    fresh = recovery(intake)
    draft = draft_followup(build_assessment(intake, (plan, old, fresh)), "BCP-01")
    assert draft["dimensions"] == ["scope_complete"]
    assert any("older than" in issue for issue in draft["uncertainties"])
    assert any("Policy, plan" in issue for issue in draft["uncertainties"])


def test_achieved_metrics_cannot_be_combined_across_exercise_originals(intake):
    first = recovery(intake, "first.txt", "Recovery exercise completed.\nAchieved RTO 30 minutes.")
    second = recovery(intake, "second.txt", "Recovery exercise completed.\nAchieved RPO 5 minutes.")
    draft = draft_followup(build_assessment(intake, (first, second)), "BCP-01")
    assert "exercise_binding" in draft["dimensions"]
    assert "same dated exercise" in draft["question"]
    assert "do not combine metrics" in draft["question"]


@pytest.mark.parametrize("headings", [("Exercise Alpha", "Exercise Beta"),
    ("Exercise ID: alpha", "Exercise ID: beta"), ("Test name: Alpha", "Test name: Beta")])
def test_metrics_from_multiple_named_exercises_in_one_original_remain_unbound(intake, headings):
    upload = recovery(intake, body=f"{headings[0]}\nRecovery exercise completed.\nAchieved RTO 30 minutes.\n"
        f"{headings[1]}\nAchieved RPO 5 minutes.")
    model = build_assessment(intake, (upload,))
    draft = draft_followup(model, "BCP-01")
    assert draft["dimensions"] == ["exercise_binding"]
    assert "one dated exercise" in draft["question"]
    assert any("multiple exercise" in issue for issue in draft["uncertainties"])
    no_approval(model)


@pytest.mark.parametrize("body,dimension,text", [
    ("Recovery exercise completed.\nAchieved RTO 900 minutes and RPO 5 minutes.", "achieved_rto_minutes", "customer limit"),
    ("Recovery exercise completed.\nAchieved RTO 30 minutes and RPO 5 minutes.\nIdentity service was excluded from the exercise.", "scope_complete", "excluded or untested"),
])
def test_dr_cited_adverse_candidates_require_reconciliation_not_auto_failure(intake, body, dimension, text):
    model = build_assessment(intake, (recovery(intake, body=body),))
    draft = draft_followup(model, "BCP-01")
    assert dimension in draft["dimensions"] and text in draft["question"]
    assert "corrective dated exercise evidence" in draft["question"]
    no_approval(model)


def test_conflicting_current_sources_are_retained_for_reconciliation(intake):
    first = recovery(intake, "first.txt")
    opposed = recovery(intake, "opposed.txt", "Recovery exercise completed.\nAchieved RTO 900 minutes and RPO 5 minutes.")
    model = build_assessment(intake, (first, opposed))
    draft = draft_followup(model, "BCP-01")
    assert draft["dimensions"] == ["conflicting_sources"]
    assert "Reconcile" in draft["question"]
    assert {c["filename"] for c in draft["citations"]} == {"first.txt", "opposed.txt"}
    no_approval(model)


@pytest.mark.parametrize("changes", [{"observed": NOW - timedelta(days=900)}, {"service": "Other service"}])
def test_stale_or_wrong_scope_metrics_cannot_narrow_followup(intake, changes):
    model = build_assessment(intake, (recovery(intake, **changes),))
    draft = draft_followup(model, "BCP-01")
    assert draft["dimensions"] != ["scope_complete"]
    assert "achieved_rto_minutes" in draft["dimensions"] or draft["dimensions"] == ["source_context"]
    assert draft["uncertainties"]
    no_approval(model)


def test_copied_preview_cannot_create_a_narrower_question(intake):
    model = build_assessment(intake, (source(intake, "plan.txt", "Target RTO 30 minutes.", kind="policy"),))
    before = draft_followup(model, "BCP-01")
    context = deepcopy(model.customer_context)
    evaluation = next(e for e in context["evaluations"] if e["requirement_id"] == "BCP-01")
    evaluation["preview"] = {"outcome_if_confirmed": "Met", "conflicts": [], "missing_dimensions": []}
    evaluation["facts"] = []
    after = draft_followup(replace(model, customer_context=context), "BCP-01")
    assert after["question"] == before["question"] and after["dimensions"] == before["dimensions"]


def test_record_keeps_generated_question_separate_from_human_rationale_without_duplicate_action(intake):
    model = build_assessment(intake, (recovery(intake),))
    draft = draft_followup(model, "BCP-01")
    revised, actions, record = request(model, rationale="I inspected the cited metrics; dependency coverage is absent.")
    assert len(actions) == 1 and actions[0].rationale != record["question"]
    reviews = [r for link in revised.scenario.assurance_links for r in link.need_reviews]
    assert reviews and reviews[0].rationale == record["question"] == draft["question"]
    assert record["draft_fingerprint"] != draft["fingerprint"]
    assert record["action_index"] == 0 and actions[0].recorded_at == STAMP
    assert current_followup(revised, actions, [record], "BCP-01") == record
    assert record["generator_version"] == GENERATOR_VERSION
    assert actions[0] in active_actions(revised, actions)
    no_approval(revised, actions)


def test_same_clock_identical_repeated_request_has_new_identity_and_invalidates_old(intake):
    model, actions, first = request(build_assessment(intake, (recovery(intake),)))
    model, actions, second = request(model, actions)
    assert actions[0] == actions[1]  # timestamp, rationale and row are deliberately identical.
    assert first["action_index"] == 0 and second["action_index"] == 1
    assert first["request_fingerprint"] != second["request_fingerprint"]
    assert current_followup(model, actions, [first], "BCP-01") is None
    assert current_followup(model, actions, [first, second], "BCP-01") == second
    assert [r["status"] for r in followup_history(model, actions, [first, second])] == ["Stale context", "Current"]
    later = record_action(model, actions, "BCP-01", "Request Evidence", actions[-1].rationale)
    later = (*later[:-1], replace(later[-1], recorded_at=STAMP))
    assert current_followup(model, later, [first, second], "BCP-01") is None


def test_request_currentness_preserves_unrelated_review_and_stales_changed_sources_policy_date(intake):
    config = tls(intake, "config.txt", kind="configuration")
    exercise = recovery(intake)
    initial = build_assessment(intake, (config, exercise))
    revised, actions, record = request(initial)
    other = tls(intake, "scan.txt", kind="test")
    need_reviews = tuple(r for link in revised.scenario.assurance_links for r in link.need_reviews)
    unchanged = build_assessment(intake, (config, other, exercise), need_reviews=need_reviews)
    assert current_followup(unchanged, actions, [record], "BCP-01") == record
    changed = build_assessment(intake, (config, exercise, recovery(intake, name="new.txt")), need_reviews=need_reviews)
    assert current_followup(changed, actions, [record], "BCP-01") is None
    tomorrow = build_assessment(replace(intake, as_of=NOW + timedelta(days=1)), (config, exercise), need_reviews=need_reviews)
    assert current_followup(tomorrow, actions, [record], "BCP-01") is None
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "2026.2"
    changed_policy = replace(intake, methodology=OrganizationMethodology.from_dict(definition))
    assert current_followup(build_assessment(changed_policy, (config, exercise), need_reviews=need_reviews), actions, [record], "BCP-01") is None


@pytest.mark.parametrize("confirmation", [False, None, "yes"])
def test_request_requires_explicit_insufficiency_and_current_draft(intake, confirmation):
    model = build_assessment(intake, (recovery(intake),))
    draft = draft_followup(model, "BCP-01")
    before = report_payload(model, ())
    with pytest.raises(ValueError):
        record_followup(model, (), "BCP-01", draft_fingerprint=draft["fingerprint"], rationale="Reviewed.",
            confirms_insufficiency=confirmation, recorded_at=STAMP)
    with pytest.raises(ValueError, match="stale"):
        record_followup(model, (), "BCP-01", draft_fingerprint="0" * 64, rationale="Reviewed.",
            confirms_insufficiency=True, recorded_at=STAMP)
    assert report_payload(model, ()) == before


@pytest.mark.parametrize("field,value", [("question", "changed"), ("dimensions", ["scope_complete", "scope_complete"]),
    ("action_index", True), ("action_index", 16), ("row_fingerprint", "bad"), ("schema_version", True),
    ("action_recorded_at", "2026-11-29T00:00:00"), ("extra", "unsupported")])
def test_strict_record_rejects_malformed_or_mutated_data(intake, field, value):
    model, actions, record = request(build_assessment(intake, (recovery(intake),)))
    changed = dict(record, **{field: value})
    with pytest.raises(ValueError):
        validate_followup(changed)
    assert current_followup(model, actions, [changed], "BCP-01") is None


@pytest.mark.parametrize("old_generator", ["M7-focused-followup-1", "M7-focused-followup-2", "M7-focused-followup-3", "M7-focused-followup-4", "M7-focused-followup-5", "M7-focused-followup-6"])
def test_historical_generator_remains_valid_but_cannot_authorize_current_request(intake, old_generator):
    model, actions, record = request(build_assessment(intake, (recovery(intake),)))
    assert GENERATOR_VERSION == "M7-focused-followup-7"
    old = dict(record, generator_version=old_generator)
    old["request_fingerprint"] = _digest({k: v for k, v in old.items() if k != "request_fingerprint"})
    detached = validate_followup(old)
    detached["dimensions"].append("other")
    assert old["dimensions"] == ["scope_complete"]
    assert current_followup(model, actions, [old], "BCP-01") is None


def test_unsupported_requirement_has_no_invented_specialist_question(intake):
    model = build_assessment(intake)
    assert draft_followup(model, "IAM-01") is None
    assert draft_followup(object(), "BCP-01") is None
    assert draft_followup(model, "BCP-01")["citations"] == []
    no_approval(model)


def test_customer_not_applicable_recovery_objectives_are_not_requested(intake):
    definition = deepcopy(intake.methodology.definition)
    definition["version"] = "2026.2"
    definition["assurance"]["rto_minutes"] = None
    definition["assurance"]["rpo_minutes"] = None
    changed = replace(intake, methodology=OrganizationMethodology.from_dict(definition))
    draft = draft_followup(build_assessment(changed, (recovery(changed, body="Recovery exercise completed."),)), "BCP-01")
    assert draft["dimensions"] == ["scope_complete"]
    assert "RTO" not in draft["question"] and "RPO" not in draft["question"]


def test_incomplete_candidate_budget_cannot_hide_uncertainty_behind_good_metrics(intake):
    upload = recovery(intake, body="Recovery exercise completed.\nAchieved RTO 30 minutes and RPO 5 minutes.\n" + "X" * 2001)
    draft = draft_followup(build_assessment(intake, (upload,)), "BCP-01")
    assert draft["dimensions"] == ["source_context"]
    assert any("incomplete:" in issue for issue in draft["uncertainties"])


def test_current_followup_is_cleared_by_latest_challenge_without_destroying_history(intake):
    model, actions, record = request(build_assessment(intake, (recovery(intake),)))
    actions = record_action(model, actions, "BCP-01", "Challenge", "Challenge the current source interpretation.")
    assert current_followup(model, actions, [record], "BCP-01") is None
    assert followup_history(model, actions, [record])[0]["status"] == "Stale context"
    assert record["question"] and record["row_fingerprint"]

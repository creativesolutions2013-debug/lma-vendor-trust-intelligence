"""Bounded durable meaning history rebuilt only from exact synthetic originals."""
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json

import pytest

import src.captured_interpretation_review as meaning
import src.resumable_assessment_state as state
from src.evidence_source_validation import _digest
from src.focused_followup import current_followup, draft_followup, record_followup
from src.guided_assessment_demo import active_actions, complete_review, record_action, report_payload
from src.organization_methodology import OrganizationMethodology, default_definition
from src.synthetic_evidence_custody import SyntheticEvidenceReceipt, SyntheticEvidenceResult
from src.upload_assessment import Intake, build_assessment, read_upload


DAY = date(2026, 11, 29)
STAMP = "2026-11-29T12:00:00+00:00"
ACTOR = {"issuer": "https://synthetic.invalid", "subject": "synthetic-analyst", "role": "Analyst"}


@pytest.fixture
def assessment():
    policy = OrganizationMethodology.from_dict(default_definition("synthetic-a"))
    intake = Intake("1001", "Synthetic vendor", "Synthetic analytics", "Synthetic reporting",
                    as_of=DAY, organization_id="synthetic-a", methodology=policy)
    sources = (
        ("tls-scan.txt", "ENC-01", "TLS scan results", "Primary listener 443: TLS 1.2 is enabled.\n"
         "Primary listener 443: TLS 1.0 and TLS 1.1 are rejected.\n"
         "Alternate production listener 9443: TLS 1.1 is enabled."),
        ("dr-exercise.txt", "BCP-01", "DR exercise results", "Recovery exercise completed.\n"
         "Achieved RTO 210 minutes and RPO 45 minutes.\nIdentity provider was excluded from the exercise."),
    )
    uploads, receipts, originals = [], [], []
    for index, (filename, rid, title, body) in enumerate(sources):
        content = (f"{title}\nService: {intake.service}\nEnvironment: {intake.environment}\n"
                   f"Observation date: {DAY}\n{body}\n").encode()
        upload = read_upload(intake, filename, content, (rid,), kind="test", observed_on=DAY)
        receipt = SyntheticEvidenceReceipt(1, 11, 101, 1001, 9001 + index, str(index + 1) * 32,
            sha256(content).hexdigest(), len(content), filename,
            datetime(2026, 11, 29, 12, tzinfo=timezone.utc), ACTOR["issuer"], ACTOR["subject"],
            "sid_synthetic", ACTOR["role"], 501)
        uploads.append(upload)
        receipts.append(receipt)
        originals.append(SyntheticEvidenceResult(receipt, content))
    packet = state.parse_state(state.encode_draft(intake, tuple(uploads), tuple(receipts)))
    return intake, tuple(uploads), tuple(originals), packet


def native(assessment):
    return build_assessment(assessment[0], assessment[1])


def review(model, records=(), rid="BCP-01", *, decision="supported", dimension=None):
    candidates = meaning.interpretation_view(model, records, requirement_id=rid)
    candidate = next(item for item in candidates if dimension is None or item["dimension"] == dimension)
    return meaning.record_interpretation(model, records, rid,
        bundle_fingerprint=candidate["bundle_fingerprint"], fact_id=candidate["fact_id"],
        fact_fingerprint=candidate["fact_fingerprint"], decision=decision,
        rationale="I reviewed the exact cited statement in its complete synthetic source.",
        confirms_meaning=decision == "supported", actor=ACTOR, recorded_at=STAMP)


def rehash(record):
    record["record_fingerprint"] = _digest({key: value for key, value in record.items()
                                             if key != "record_fingerprint"})
    return record


def focused(model, actions=(), rid="BCP-01"):
    draft = draft_followup(model, rid)
    return record_followup(model, actions, rid, draft_fingerprint=draft["fingerprint"],
        rationale="The supplied exercise leaves the tested dependency scope unclear.",
        confirms_insufficiency=True, recorded_at=STAMP)


@pytest.mark.parametrize("version", [1, 2])
def test_legacy_packets_remain_canonical_and_inert_without_meaning_history(assessment, version, monkeypatch):
    model, packet = native(assessment), assessment[3]
    if version == 2:
        model, actions, followup = focused(model)
        packet = state.append_followup_state(packet, model, actions, followup)
    def forbidden(*args, **kwargs):
        pytest.fail("Legacy state entered the new meaning-review lifecycle.")
    monkeypatch.setattr(state, "apply_review_overlay", forbidden)
    encoded = state.encode_state(packet)
    restored = state.restore_state(packet, assessment[2], as_of=DAY)
    assert state.encode_state(packet) == encoded
    assert state.encode_state(state.parse_state(encoded)) == encoded
    assert packet["schema_version"] == version and "interpretation_reviews" not in packet
    assert restored.interpretation_reviews == ()
    assert "interpretation_reviews" not in restored.model.customer_context
    assert restored.model == model


def test_v3_append_preserves_native_histories_and_stales_only_reviewed_requirement(assessment):
    model, packet = native(assessment), assessment[3]
    actions = record_action(model, (), "ENC-01", "Create Finding", "Review the cited alternate listener.")
    model, actions, followup = focused(model, actions)
    packet = state.append_followup_state(packet, model, actions, followup)
    completion = complete_review(model, actions)
    packet = state.with_review_state(packet, model, actions, completion)
    before = deepcopy(packet)
    record = review(model)
    updated = state.append_interpretation_state(packet, model, record)
    assert packet == before
    assert updated["schema_version"] == 3 and updated["interpretation_reviews"] == [record]
    for field in ("sources", "actions", "need_reviews", "followups", "completion"):
        assert updated[field] == packet[field]
    restored = state.restore_state(updated, assessment[2], as_of=DAY)
    assert restored.interpretation_reviews == (record,)
    assert restored.actions == actions and restored.followups == (followup,)
    assert restored.completion is None and restored.completion_stale
    assert [action.requirement_id for action in active_actions(restored.model, actions)] == ["ENC-01"]
    assert current_followup(restored.model, actions, restored.followups, "BCP-01") is None
    assert meaning.interpretation_history(restored.model, restored.interpretation_reviews)[0]["status"] == "Current"
    report = report_payload(restored.model, actions)
    assert all(row["outcome"] in ("Needs Review", "Evidence Missing") for row in report["requirements"])
    assert report["risk"]["residual_score"] is None and report["risk"]["approved_risk"] is False
    assert report["review_completion"]["vendor_approved"] is False


def test_v3_survives_ordinary_review_finish_and_new_focused_request(assessment):
    model, packet = native(assessment), assessment[3]
    record = review(model)
    packet = state.append_interpretation_state(packet, model, record)
    restored = state.restore_state(packet, assessment[2], as_of=DAY)
    actions = record_action(restored.model, (), "BCP-01", "Accept", "Meaning review remains separate from sufficiency.")
    completion = complete_review(restored.model, actions)
    packet = state.with_review_state(packet, restored.model, actions, completion)
    finished = state.restore_state(packet, assessment[2], as_of=DAY)
    assert finished.completion == completion and not finished.completion_stale
    assert packet["interpretation_reviews"] == [record]
    model, actions, followup = focused(finished.model, finished.actions)
    updated = state.append_followup_state(packet, model, actions, followup)
    assert updated["schema_version"] == 3 and updated["interpretation_reviews"] == [record]
    assert updated["completion"] == packet["completion"]
    assert state.restore_state(updated, assessment[2], as_of=DAY).followups == (followup,)


def test_same_timestamp_supersession_remains_append_only_and_changes_completion(assessment):
    model, packet = native(assessment), assessment[3]
    first = review(model)
    packet = state.append_interpretation_state(packet, model, first)
    restored = state.restore_state(packet, assessment[2], as_of=DAY)
    completion = complete_review(restored.model, ())
    packet = state.with_review_state(packet, restored.model, (), completion)
    second = review(restored.model, (first,), decision="ambiguous", dimension=first["candidate"]["dimension"])
    updated = state.append_interpretation_state(packet, restored.model, second)
    assert second["recorded_at"] == first["recorded_at"]
    assert second["record_index"] == 1 and second["record_fingerprint"] != first["record_fingerprint"]
    assert updated["interpretation_reviews"] == [first, second]
    resumed = state.restore_state(updated, assessment[2], as_of=DAY)
    assert [item["status"] for item in meaning.interpretation_history(resumed.model, resumed.interpretation_reviews)] == ["Superseded", "Current"]
    assert resumed.completion is None and resumed.completion_stale


@pytest.mark.parametrize("change", ["date", "policy", "source"])
def test_changed_verified_context_retains_stale_meaning_history(assessment, change):
    model, packet = native(assessment), assessment[3]
    record = review(model)
    packet = state.append_interpretation_state(packet, model, record)
    current_day, originals = DAY, assessment[2]
    if change == "date":
        current_day += timedelta(days=1)
    elif change == "policy":
        definition = json.loads(packet["methodology"])
        definition["version"] = "2"
        definition["assurance"]["rto_minutes"] = 60
        policy = OrganizationMethodology.from_dict(definition)
        packet["methodology"], packet["methodology_sha256"] = policy.json_text, policy.fingerprint
    else:
        content = originals[1].content + b"Additional synthetic dependency remains untested.\n"
        receipt = replace(originals[1].receipt, evidence_id=9003, generation="3" * 32,
                          sha256=sha256(content).hexdigest(), byte_length=len(content))
        upload = read_upload(assessment[0], receipt.document_name, content, ("BCP-01",),
                             kind="test", observed_on=DAY)
        draft = state.parse_state(state.encode_draft(assessment[0],
            (assessment[1][0], upload), (originals[0].receipt, receipt)))
        packet["sources"] = draft["sources"]
        originals = (originals[0], SyntheticEvidenceResult(receipt, content))
    restored = state.restore_state(packet, originals, as_of=current_day)
    assert restored.interpretation_reviews == (record,)
    assert meaning.interpretation_history(restored.model, restored.interpretation_reviews)[0]["status"] == "Stale context"
    assert restored.uploads[0].evidence.source.captured_on == DAY


@pytest.mark.parametrize("mutation", ["missing_ledger", "missing_followups", "v2_ledger", "unknown_field",
                                        "duplicate", "index", "bool_index", "digest", "too_many"])
def test_strict_v3_fields_order_digest_and_bounds_deny(assessment, mutation):
    model = native(assessment)
    record = review(model)
    packet = state.append_interpretation_state(assessment[3], model, record)
    if mutation == "missing_ledger":
        del packet["interpretation_reviews"]
    elif mutation == "missing_followups":
        del packet["followups"]
    elif mutation == "v2_ledger":
        packet["schema_version"] = 2
    elif mutation == "unknown_field":
        packet["meaning_approved"] = True
    elif mutation == "duplicate":
        packet["interpretation_reviews"].append(deepcopy(record))
    elif mutation in ("index", "bool_index"):
        record = deepcopy(record)
        record["record_index"] = 1 if mutation == "index" else True
        packet["interpretation_reviews"] = [rehash(record)]
    elif mutation == "digest":
        packet["interpretation_reviews"][0]["rationale"] = "Changed historical meaning."
    else:
        packet["interpretation_reviews"] *= 17
    with pytest.raises(ValueError):
        state.encode_state(packet)


def test_v3_total_state_limit_remains_64_kib_without_truncation(assessment):
    model = native(assessment)
    record = review(model)
    packet = state.append_interpretation_state(assessment[3], model, record)
    records = []
    for index in range(16):
        item = deepcopy(record)
        item["record_index"] = index
        item["context"]["threshold"] = "Synthetic supplied threshold " + "x" * 4000
        item["rationale"] = "Synthetic historical rationale " + "x" * 1000
        item = rehash(item)
        meaning.validate_interpretation(item)
        records.append(item)
    packet["interpretation_reviews"] = records
    with pytest.raises(ValueError, match="64 KiB"):
        state.encode_state(packet)


def test_unknown_helper_history_remains_readable_and_inert(assessment):
    model = native(assessment)
    packet = state.append_interpretation_state(assessment[3], model, review(model))
    historical = packet["interpretation_reviews"][0]
    historical["helper_version"] = "unknown-future-helper"
    rehash(historical)
    encoded = state.encode_state(packet)
    restored = state.restore_state(packet, assessment[2], as_of=DAY)
    assert restored.interpretation_reviews == (historical,)
    assert state.encode_state(packet) == encoded
    assert meaning.interpretation_history(restored.model, restored.interpretation_reviews)[0]["status"] == "Stale context"


@pytest.mark.parametrize("mutation", ["stale", "replay", "unknown_helper", "foreign_assessment"])
def test_native_append_requires_one_current_next_record(assessment, mutation):
    model, packet = native(assessment), assessment[3]
    record = review(model)
    if mutation == "stale":
        model = build_assessment(replace(assessment[0], as_of=DAY + timedelta(days=1)), assessment[1])
    elif mutation == "replay":
        packet = state.append_interpretation_state(packet, model, record)
    elif mutation == "unknown_helper":
        record["helper_version"] = "unknown-future-helper"
        record = rehash(record)
    else:
        model = build_assessment(replace(assessment[0], assessment_id="2002"), assessment[1])
    with pytest.raises(ValueError):
        state.append_interpretation_state(packet, model, record)


def test_restore_checks_originals_before_applying_any_meaning_overlay(assessment, monkeypatch):
    model = native(assessment)
    packet = state.append_interpretation_state(assessment[3], model, review(model))
    def forbidden(*args, **kwargs):
        pytest.fail("Meaning history was applied before custody bytes were verified.")
    monkeypatch.setattr(state, "apply_review_overlay", forbidden)
    wrong = replace(assessment[2][1], content=b"Wrong original")
    with pytest.raises(ValueError):
        state.restore_state(packet, (assessment[2][0], wrong), as_of=DAY)

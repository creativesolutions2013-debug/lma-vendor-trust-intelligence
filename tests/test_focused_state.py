"""Strict focused-request history extends new revisions without changing v1."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256

import pytest

import src.focused_followup as focused
from src.evidence_source_validation import _digest
from src.focused_followup import current_followup, record_followup
from src.guided_assessment_demo import active_actions, complete_review
from src.resumable_assessment_state import (
    MAX_ACTIONS, MAX_STATE_BYTES, append_followup_state, encode_draft, encode_state, parse_state,
    restore_state, with_review_state,
)
from src.synthetic_evidence_custody import SyntheticEvidenceResult
from src.upload_assessment import build_assessment, read_upload, record_upload_review
from test_resumable_assessment_state import CONTENT, DAY, original, results


STAMP = "2026-11-20T12:00:00+00:00"


def request(model, actions=(), *, rationale="The policy does not show a completed exercise."):
    draft = focused.draft_followup(model, "BCP-01")
    assert draft is not None
    return record_followup(model, actions, "BCP-01",
        draft_fingerprint=draft["fingerprint"], rationale=rationale,
        confirms_insufficiency=True, recorded_at=STAMP)


def packet_with_request(original):
    model = build_assessment(original[0], (original[1],))
    model, actions, record = request(model)
    packet = append_followup_state(original[3], model, actions, record)
    return model, actions, record, packet


def resign(record):
    record["request_fingerprint"] = _digest({key: value for key, value in record.items()
                                               if key != "request_fingerprint"})
    return record


def test_different_records_cannot_claim_the_same_analyst_action(original):
    _, _, record, packet = packet_with_request(original)
    duplicate = deepcopy(record)
    duplicate['generator_version'] = 'historical-generator'
    resign(duplicate)
    packet['followups'].append(duplicate)
    with pytest.raises(ValueError, match='Duplicate or unlinked'):
        encode_state(packet)


def test_v1_round_trip_and_legacy_annotation_do_not_create_focused_request(original):
    initial = encode_state(original[3])
    assert original[3]["schema_version"] == 1 and "followups" not in original[3]
    restored = restore_state(parse_state(initial), results(original), as_of=DAY)
    assert restored.followups == ()
    assert encode_state(parse_state(initial)) == initial
    model, actions = record_upload_review(restored.model, (), "BCP-01", "Request Evidence",
        "Provide completed recovery results.", confirms_insufficiency=True)
    reviewed = with_review_state(original[3], model, actions, None)
    assert reviewed["schema_version"] == 1 and "followups" not in reviewed
    restored = restore_state(reviewed, results(original), as_of=DAY)
    assert current_followup(restored.model, restored.actions, restored.followups, "BCP-01") is None


def test_native_request_promotes_only_new_packet_and_round_trips_exact_history(original):
    before = encode_state(original[3])
    model, actions, record, packet = packet_with_request(original)
    assert encode_state(original[3]) == before
    assert packet["schema_version"] == 2 and packet["followups"] == [record]
    encoded = encode_state(packet)
    assert len(encoded) <= MAX_STATE_BYTES and encode_state(parse_state(encoded)) == encoded
    restored = restore_state(packet, results(original), as_of=DAY)
    assert restored.followups == (record,) and restored.actions == actions
    assert current_followup(restored.model, restored.actions, restored.followups, "BCP-01") == record
    assert restored.uploads == (original[1],)
    assert all(not fact.confirmed for row in restored.model.worklist.rows for fact in row.review.facts)


def test_previous_completion_and_request_history_survive_later_native_review(original):
    model = build_assessment(original[0], (original[1],))
    complete = complete_review(model, ())
    completed = with_review_state(original[3], model, (), complete)
    model, actions, record = request(model)
    requested = append_followup_state(completed, model, actions, record)
    assert requested["completion"] == completed["completion"]
    restored = restore_state(requested, results(original), as_of=DAY)
    assert restored.completion is None and restored.completion_stale
    model, actions = record_upload_review(restored.model, restored.actions, "ENC-01", "Challenge",
        "An unrelated transport review remains open.")
    updated = with_review_state(requested, model, actions, None)
    assert updated["schema_version"] == 2 and updated["followups"] == [record]
    resumed = restore_state(updated, results(original), as_of=DAY)
    assert current_followup(resumed.model, resumed.actions, resumed.followups, "BCP-01") == record


@pytest.mark.parametrize("change", ["date", "context", "latest_action"])
def test_stale_request_is_retained_without_becoming_current(original, change):
    model, actions, record, packet = packet_with_request(original)
    day = DAY
    if change == "date":
        day += timedelta(days=1)
    elif change == "context":
        packet["intake"]["use_case"] = "A changed customer business purpose"
    else:
        model, actions = record_upload_review(model, actions, "BCP-01", "Challenge",
            "The prior evidence request needs a different analyst judgment.")
        packet = with_review_state(packet, model, actions, None)
    restored = restore_state(packet, results(original), as_of=day)
    assert restored.followups == (record,)
    assert current_followup(restored.model, restored.actions, restored.followups, "BCP-01") is None
    updated = with_review_state(packet, restored.model, restored.actions, None)
    assert updated["followups"] == [record]


def test_same_clock_repeated_request_retains_distinct_action_bound_records(original):
    model, actions, first, packet = packet_with_request(original)
    model, actions, second = request(model, actions, rationale="A new explicit request at the same clock.")
    assert second["action_recorded_at"] == first["action_recorded_at"]
    assert first["action_index"] == 0 and second["action_index"] == 1
    assert first["request_fingerprint"] != second["request_fingerprint"]
    updated = append_followup_state(packet, model, actions, second)
    assert updated["followups"] == [first, second]
    restored = restore_state(updated, results(original), as_of=DAY)
    assert current_followup(restored.model, restored.actions, (first,), "BCP-01") is None
    assert current_followup(restored.model, restored.actions, restored.followups, "BCP-01") == second


def test_old_generator_record_remains_inert_history_instead_of_becoming_current(original):
    _, _, _, packet = packet_with_request(original)
    historical = packet["followups"][0]
    historical["generator_version"] = "historical-synthetic-generator"
    resign(historical)
    restored = restore_state(packet, results(original), as_of=DAY)
    assert restored.followups == (historical,)
    assert current_followup(restored.model, restored.actions, restored.followups, "BCP-01") is None
    assert with_review_state(packet, restored.model, restored.actions, None)["followups"] == [historical]


@pytest.mark.parametrize("upgrade", ["generator", "question"])
@pytest.mark.parametrize("later_action", ["Challenge", "current request"])
def test_valid_prior_request_completion_stales_on_upgrade_until_explicit_new_judgment(
        original, monkeypatch, upgrade, later_action):
    model = build_assessment(original[0], (original[1],))
    model, actions = record_upload_review(model, (), "ENC-01", "Challenge",
        "Keep the independent transport review current.")
    # This creates a genuine native request and completion using the earlier
    # generator. No stored fingerprint or history is edited to simulate it.
    with monkeypatch.context() as prior:
        if upgrade == "generator":
            prior.setattr(focused, "GENERATOR_VERSION", "M7-focused-followup-prior")
        else:
            generate = focused.draft_followup

            def earlier_draft(model, requirement_id):
                draft = generate(model, requirement_id)
                if draft is not None:
                    draft["question"] = "Earlier question wording: " + draft["question"]
                    draft["fingerprint"] = _digest({key: draft[key] for key in
                        ("generator_version", "requirement_id", "row_fingerprint", "question", "dimensions")})
                return draft

            prior.setattr(focused, "draft_followup", earlier_draft)
        model, actions, historical = request(model, actions)
        requested = append_followup_state(original[3], model, actions, historical)
        prior_completion = complete_review(model, actions)
        packet = with_review_state(requested, model, actions, prior_completion)
        assert restore_state(packet, results(original), as_of=DAY).completion == prior_completion

    restored = restore_state(packet, results(original), as_of=DAY)
    # The existing completion hash alone cannot detect a generator upgrade.
    assert complete_review(restored.model, restored.actions).fingerprint == packet["completion"]["fingerprint"]
    assert restored.followups == (historical,)
    assert current_followup(restored.model, restored.actions, restored.followups, "BCP-01") is None
    assert restored.completion is None and restored.completion_stale
    assert actions[0] in active_actions(restored.model, restored.actions)

    if later_action == "Challenge":
        model, actions = record_upload_review(restored.model, restored.actions, "BCP-01", "Challenge",
            "I reviewed the upgraded question and supersede the earlier request.")
        updated = with_review_state(packet, model, actions, complete_review(model, actions))
    else:
        model, actions, current = request(restored.model, restored.actions,
            rationale="I reviewed the newly generated question and request this evidence.")
        requested = append_followup_state(packet, model, actions, current)
        updated = with_review_state(requested, model, actions, complete_review(model, actions))
    resumed = restore_state(updated, results(original), as_of=DAY)
    assert resumed.completion is not None and not resumed.completion_stale
    assert resumed.followups[0] == historical
    assert actions[0] in active_actions(resumed.model, resumed.actions)


def test_old_generator_request_inactive_after_changed_source_does_not_block_new_completion(original, monkeypatch):
    with monkeypatch.context() as prior:
        prior.setattr(focused, "GENERATOR_VERSION", "M7-focused-followup-prior")
        model, actions, record, historical = packet_with_request(original)

    content = CONTENT + b"\nNew synthetic source context for analyst review."
    receipt = replace(original[2], evidence_id=9002, generation="b" * 32,
        sha256=sha256(content).hexdigest(), byte_length=len(content))
    upload = read_upload(original[0], receipt.document_name, content, ("BCP-01",), kind="policy", observed_on=DAY)
    packet = parse_state(encode_draft(original[0], (upload,), (receipt,)))
    packet.update(schema_version=2, followups=historical["followups"], actions=historical["actions"],
                  need_reviews=historical["need_reviews"])
    source_results = (SyntheticEvidenceResult(receipt, content),)
    restored = restore_state(packet, source_results, as_of=DAY)
    assert restored.followups == (record,) and not active_actions(restored.model, restored.actions)
    updated = with_review_state(packet, restored.model, restored.actions,
        complete_review(restored.model, restored.actions))
    resumed = restore_state(updated, source_results, as_of=DAY)
    assert resumed.completion is not None and not resumed.completion_stale
    assert resumed.followups == (record,)


@pytest.mark.parametrize("attack", ["duplicate", "unlinked", "wrong_requirement", "wrong_row", "wrong_time"])
def test_history_must_link_exact_indexed_action_even_with_rehashed_request(original, attack):
    _, _, record, packet = packet_with_request(original)
    if attack == "duplicate":
        packet["followups"].append(deepcopy(record))
    else:
        forged = packet["followups"][0]
        if attack == "unlinked":
            forged["action_index"] = 1
        elif attack == "wrong_requirement":
            forged["requirement_id"] = "ENC-01"
        elif attack == "wrong_row":
            forged["row_fingerprint"] = "a" * 64
        else:
            forged["action_recorded_at"] = "2026-11-20T12:00:01+00:00"
        resign(forged)
    with pytest.raises(ValueError):
        encode_state(packet)


@pytest.mark.parametrize("attack", ["unknown", "downgrade", "not_list", "too_many", "missing", "bool_version"])
def test_strict_versioned_top_level_and_history_bounds(original, attack):
    _, _, _, packet = packet_with_request(original)
    if attack == "unknown":
        packet["approved"] = True
    elif attack == "downgrade":
        packet["schema_version"] = 1
    elif attack == "not_list":
        packet["followups"] = {}
    elif attack == "too_many":
        packet["followups"] *= MAX_ACTIONS + 1
    elif attack == "missing":
        del packet["followups"]
    else:
        packet["schema_version"] = True
    with pytest.raises(ValueError):
        encode_state(packet)


def test_duplicate_append_and_stale_native_record_are_rejected_without_mutating_history(original):
    model, actions, record, packet = packet_with_request(original)
    before = encode_state(packet)
    with pytest.raises(ValueError):
        append_followup_state(packet, model, actions, record)
    assert encode_state(packet) == before
    model, actions = record_upload_review(model, actions, "BCP-01", "Challenge", "A later judgment supersedes it.")
    with pytest.raises(ValueError):
        append_followup_state(packet, model, actions, record)
    assert encode_state(packet) == before

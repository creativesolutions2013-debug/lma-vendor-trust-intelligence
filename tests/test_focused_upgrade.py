"""An older generated question cannot retain current completion/report authority."""
from io import BytesIO
import json
from zipfile import ZipFile

import pytest

import src.focused_followup as focused
from src.guided_assessment_demo import active_actions, completion_is_current
from src.resumable_assessment_state import encode_draft
from src.synthetic_analyst_workspace import render_workspace
from test_resumable_assessment import assessment_ctx, _source
from test_vendor_source_append import _metadata


# Exact inventory-only output from 0ee51ae's generator 1, which incorrectly
# joined primary configuration and alternate scan records by their shared port.
# Construct native historical state with that generator output, so CI needs no
# historical git checkout and never edits persisted records or their hashes.
OLD_QUESTION = ("Provide the assessed endpoint inventory and identify any production or alternate endpoints "
    "absent from the supplied configuration and scans, with records for those remaining endpoints; "
    "the supplied endpoint protocol statements are retained for analyst review.")


def _tls_source(ctx, name, endpoint, kind):
    header = "Configuration export" if kind == "configuration" else "TLS scan results"
    content = (f"{header}\nService: {ctx.intake.service}\nEnvironment: {ctx.intake.environment}\n"
        f"Observation date: {ctx.clock[0].date()}\n"
        f"{endpoint} listener 443: TLS 1.2 is enabled.\n"
        f"{endpoint} listener 443: TLS 1.0 and TLS 1.1 are disabled.\n").encode()
    return _source(ctx, name, content, requirements=("ENC-01",), kind=kind)


def _old_completed(ctx, monkeypatch, *, response=False):
    sources = (_tls_source(ctx, "primary-configuration.txt", "Primary", "configuration"),
               _tls_source(ctx, "alternate-scan.txt", "Alternate", "test"), _source(ctx))
    uploads, receipts = zip(*sources)
    saved = ctx.service.save(1001, expected_revision=0,
        draft=encode_draft(ctx.intake, tuple(uploads), tuple(receipts)))
    assert saved is not None
    unrelated = ctx.service.record_review(1001, expected_revision=saved.revision, requirement_id="BCP-01",
        action="Challenge", rationale="The unrelated recovery evidence remains an open analyst review.")
    assert unrelated is not None
    with monkeypatch.context() as old:
        old.setattr(focused, "GENERATOR_VERSION", "M7-focused-followup-1")
        old.setattr(focused, "_tls_question", lambda *args: (["endpoint_scope"], OLD_QUESTION))
        before = ctx.service.resume(1001)
        draft = next(item for item in before.report["focused_followup_drafts"] if item["requirement_id"] == "ENC-01")
        assert draft["question"] == OLD_QUESTION
        requested = ctx.service.request_followup(1001, expected_revision=before.revision,
            requirement_id="ENC-01", draft_fingerprint=draft["fingerprint"],
            rationale="Need remaining endpoint coverage.", confirms_insufficiency=True)
        assert requested is not None
        finished = ctx.service.finish(1001, expected_revision=requested.revision)
        assert finished is not None
        completed = ctx.service.resume(1001)
        assert completed.completion is not None and not completed.completion_stale
        assert any(request["question"] == OLD_QUESTION for request in completed.report["targeted_requests"])
        if response:
            upload, receipt = _tls_source(ctx, "vendor-alternate-configuration.txt", "Alternate", "configuration")
            record = {key: value for key, value in completed.report["focused_followups"][0].items()
                      if key not in ("status", "semantic_confirmation", "governed_decision")}
            metadata = _metadata(ctx, schema_version=2, requirement_id="ENC-01", kind="configuration", followup=record)
            appended = ctx.service.append_vendor_source(1001, expected_revision=completed.revision,
                receipt=receipt, metadata=metadata)
            assert appended is not None
    return completed


def _row(report, requirement):
    return next(row for row in report["requirements"] if row["requirement_id"] == requirement)


def _live_questions(report):
    return [request["question"] for request in report["targeted_requests"]]


def test_actual_old_tls_question_completion_is_stale_and_all_live_report_surfaces_require_review(assessment_ctx, monkeypatch):
    ctx = assessment_ctx
    before = _old_completed(ctx, monkeypatch)
    current = ctx.service.resume(1001)
    assert current is not None
    # The historical source/annotation contract still matches; only the new
    # focused-question guard can prevent this completion from staying current.
    assert completion_is_current(current.model, current.actions, before.completion)
    assert current.actions[-1] in active_actions(current.model, current.actions)
    assert current.completion is None and current.completion_stale
    report = current.report
    assert report["focused_followup_re_review_required"] == ["ENC-01"]
    html = render_workspace(current.intake, current, 'synthetic-csrf')
    assert '<button type="submit" disabled>Finish review' in html
    assert 'record a new action before finishing' in html
    assert report["persistence"]["historical_completion"]["fingerprint"] == before.completion.fingerprint
    assert report["focused_followups"][0]["question"] == OLD_QUESTION
    assert report["focused_followups"][0]["status"] == "Stale context"
    actions = {action["requirement_id"]: action for action in report["analyst_actions"]}
    assert actions["ENC-01"]["status"] == "Stale context" and actions["ENC-01"]["active"] is False
    assert actions["BCP-01"]["status"] == "Current" and actions["BCP-01"]["active"] is True
    assert all(review["status"] == "Stale context" and review["active"] is False
               for review in report["evidence_gap_reviews"] if review["requirement_id"] == "ENC-01")
    assert OLD_QUESTION not in _live_questions(report)
    row = _row(report, "ENC-01")
    assert row["next_action"] != OLD_QUESTION and "Re-review" in row["next_action"]
    assert row["presentation"]["next_action"] == row["next_action"]
    assert all(need["rationale"] != OLD_QUESTION for need in row["needs"])
    assert any(need.get("historical_rationale") == OLD_QUESTION for need in row["needs"])
    metrics = report["question_metrics"]
    assert metrics["distinct_targeted_requests"] == len(report["targeted_requests"])
    assert metrics["withheld_stale_focused_requests"] > 0
    assert "withheld" in report["targeted_request_count_label"]
    assert report["evidence_manifest"] == before.report["evidence_manifest"]
    assert ctx.service.finish(1001, expected_revision=current.revision) is None
    assert ctx.service.resume(1001).state_sha256 == current.state_sha256
    with ZipFile(BytesIO(current.package)) as archive:
        assert json.loads(archive.read("report.json")) == report
        assert b"withheld" in archive.read("summary.html")
        assert OLD_QUESTION.encode() in archive.read("report.json")  # Retained historical wording.


@pytest.mark.parametrize("review", ["Challenge", "new_focused_request", "manual_same_wording"])
def test_explicit_new_human_review_clears_finish_gate_without_unmasking_unapproved_old_wording(assessment_ctx, monkeypatch, review):
    ctx = assessment_ctx
    _old_completed(ctx, monkeypatch)
    current = ctx.service.resume(1001)
    if review == "new_focused_request":
        draft = next(item for item in current.report["focused_followup_drafts"] if item["requirement_id"] == "ENC-01")
        assert draft["question"] != OLD_QUESTION
        saved = ctx.service.request_followup(1001, expected_revision=current.revision,
            requirement_id="ENC-01", draft_fingerprint=draft["fingerprint"],
            rationale="I re-reviewed the corrected primary and alternate endpoint bindings.", confirms_insufficiency=True)
    else:
        saved = ctx.service.record_review(1001, expected_revision=current.revision, requirement_id="ENC-01",
            action="Request Evidence" if review == "manual_same_wording" else "Challenge",
            rationale=OLD_QUESTION if review == "manual_same_wording" else "I challenge the old generated scope question.",
            confirms_insufficiency=review == "manual_same_wording")
    assert saved is not None
    after = ctx.service.resume(1001)
    assert after.report["focused_followup_re_review_required"] == []
    html = render_workspace(after.intake, after, 'synthetic-csrf')
    assert '<button type="submit">Finish review' in html
    assert '<button type="submit" disabled>Finish review' not in html
    assert 'record a new action before finishing' not in html
    assert after.report["focused_followups"][0]["question"] == OLD_QUESTION
    if review == "manual_same_wording":
        assert OLD_QUESTION in _live_questions(after.report)
        old_record = {key: value for key, value in after.report["focused_followups"][0].items()
                      if key not in ('status', 'semantic_confirmation', 'governed_decision')}
        assert focused.current_followup(after.model, after.actions, (old_record,), "ENC-01") is None
    else:
        assert OLD_QUESTION not in _live_questions(after.report)
    assert ctx.service.finish(1001, expected_revision=after.revision) is not None
    assert ctx.service.resume(1001).completion is not None


def test_captured_response_makes_old_request_inactive_without_blocking_reassessment_completion(assessment_ctx, monkeypatch):
    ctx = assessment_ctx
    _old_completed(ctx, monkeypatch, response=True)
    current = ctx.service.resume(1001)
    assert current.completion is None and current.completion_stale
    assert current.actions[-1] not in active_actions(current.model, current.actions)
    assert current.report["focused_followup_re_review_required"] == []
    assert ctx.service.finish(1001, expected_revision=current.revision) is not None
    assert ctx.service.resume(1001).completion is not None

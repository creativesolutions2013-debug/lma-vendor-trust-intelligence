"""Focused responses retain exact request provenance under current authority."""
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from threading import Event

import pytest
from sqlalchemy import event, func, select, update

from src.db import OrganizationMembership, SyntheticAssessmentRevision, SyntheticVendorHandoff
from src.resumable_assessment_state import encode_draft, parse_state
from src.evidence_source_validation import _digest
from src.organization_methodology import OrganizationMethodology
from src.synthetic_analyst_workspace import PilotWorkspace
from src.synthetic_handoff_provenance import encode_handoff_metadata
from test_resumable_assessment import assessment_ctx, _source
from test_synthetic_vendor_handoff import handoff_ctx, deliver, count


def _packet(ctx):
    with ctx.factory() as session:
        return parse_state(session.execute(select(SyntheticAssessmentRevision.state_payload)
            .where(SyntheticAssessmentRevision.assessment_id == 1001)
            .order_by(SyntheticAssessmentRevision.revision.desc()).limit(1)).scalar_one())


def _request(ctx, requirement_id="BCP-01"):
    current = ctx.service.resume(1001)
    draft = next(item for item in current.report["focused_followup_drafts"]
                 if item["requirement_id"] == requirement_id)
    saved = ctx.service.request_followup(1001, expected_revision=current.revision,
        requirement_id=requirement_id, draft_fingerprint=draft["fingerprint"],
        rationale="The cited synthetic material leaves this requirement unresolved.",
        confirms_insufficiency=True)
    assert saved is not None
    record = _packet(ctx)["followups"][-1]
    return saved, record


def _invite(ctx):
    saved, record = _request(ctx)
    issued = ctx.handoff.create(ctx.handle, ctx.identity, saved.revision, "BCP-01", followup=True)
    assert issued is not None and issued.question == record["question"]
    return issued, record


def _metadata(pending):
    return dict(schema_version=2, invitation_id=pending.invitation_id,
        vendor_issuer=pending.vendor_issuer, vendor_subject=pending.vendor_subject,
        vendor_session_id=pending.vendor_session_id, vendor_role="Authenticated synthetic invitee",
        submitted_at=pending.submitted_at.isoformat(), kind=pending.kind,
        observed_on=pending.observed_on.isoformat() if pending.observed_on else None,
        requirement_id=pending.requirement_id, inviter_issuer=pending.inviter_issuer,
        inviter_subject=pending.inviter_subject, inviter_session_id=pending.inviter_session_id,
        followup=json.loads(pending.followup.decode("ascii")))


def _stage(ctx, issued):
    pending = ctx.handoff.begin_capture(ctx.handle, ctx.identity, issued.invitation_id)
    assert pending is not None
    receipt = ctx.custody.save(1001, pending.content, document_name=pending.filename)
    assert receipt is not None
    assert ctx.handoff.record_capture(ctx.handle, ctx.identity, issued.invitation_id, receipt)
    return pending, receipt


def test_legacy_request_annotation_cannot_authorize_a_focused_invitation(handoff_ctx):
    ctx = handoff_ctx
    saved = ctx.service.record_review(1001, expected_revision=1, requirement_id="BCP-01",
        action="Request Evidence", rationale="Provide a completed recovery test.", confirms_insufficiency=True)
    assert saved is not None and _packet(ctx)["schema_version"] == 1
    assert ctx.handoff.create(ctx.handle, ctx.identity, saved.revision, "BCP-01", followup=True) is None
    # The explicit initial collection path remains compatible.
    assert ctx.handoff.create(ctx.handle, ctx.identity, saved.revision, "BCP-01") is not None


def test_followup_response_retains_exact_question_original_and_history_after_reassessment(handoff_ctx):
    ctx = handoff_ctx
    issued, record = _invite(ctx)
    assert deliver(ctx, issued)
    pending = ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id)
    assert type(pending.followup) is bytes and json.loads(pending.followup) == record
    before = ctx.service.resume(1001)
    assert PilotWorkspace(ctx.factory, ctx.intake).capture_vendor_submission(
        ctx.handle, ctx.identity, before.revision, ctx.handoff, issued.invitation_id)
    after = ctx.service.resume(1001)
    assert after.revision == before.revision + 1
    assert _packet(ctx)["followups"] == [record]
    source = next(source for source in after.report["persistence"]["source_custody"]
                  if source["filename"] == pending.filename)
    assert source["sha256"] == sha256(pending.content).hexdigest()
    assert source["vendor_delivery"] == _metadata(pending)
    assert source["vendor_delivery"]["followup"]["question"] == issued.question
    assert ctx.handoff.list_invitations(ctx.handle, ctx.identity)[0].status == "imported"
    assert not deliver(ctx, issued)
    assert ctx.handoff.create(ctx.handle, ctx.identity, after.revision, "BCP-01", followup=True) is None


def test_unrelated_review_revision_preserves_current_request_and_allows_scoped_delivery(handoff_ctx):
    ctx = handoff_ctx
    issued, record = _invite(ctx)
    current = ctx.service.resume(1001)
    saved = ctx.service.record_review(1001, expected_revision=current.revision, requirement_id="ENC-01",
        action="Challenge", rationale="An unrelated synthetic TLS review.")
    assert saved is not None
    assert deliver(ctx, issued)
    pending = ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id)
    assert pending.expected_revision == saved.revision and json.loads(pending.followup) == record


@pytest.mark.parametrize("boundary", ["submission", "capture", "append"])
def test_new_same_clock_generic_request_invalidates_old_request_at_every_boundary(handoff_ctx, boundary):
    ctx = handoff_ctx
    issued, record = _invite(ctx)
    if boundary != "submission":
        assert deliver(ctx, issued)
    if boundary == "append":
        pending, receipt = _stage(ctx, issued)
    current = ctx.service.resume(1001)
    changed = ctx.service.record_review(1001, expected_revision=current.revision, requirement_id="BCP-01",
        action="Request Evidence", rationale="A new explicit review supersedes the prior request.",
        confirms_insufficiency=True)
    assert changed is not None
    assert ctx.clock[0].isoformat() == record["action_recorded_at"]
    if boundary == "submission":
        assert not deliver(ctx, issued)
    elif boundary == "capture":
        assert ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id) is None
        with ctx.handoff.capture_operation(ctx.handle, ctx.identity, issued.invitation_id) as allowed:
            assert not allowed
        assert ctx.handoff.revoke(ctx.handle, ctx.identity, issued.invitation_id)
    else:
        assert ctx.service.append_vendor_source(1001, expected_revision=changed.revision,
            receipt=receipt, metadata=_metadata(pending)) is None
    with ctx.factory() as session:
        assert session.execute(select(func.count()).select_from(SyntheticVendorHandoff)).scalar_one() == 0


@pytest.mark.parametrize("change", ["source", "threshold"])
def test_changed_source_or_threshold_withholds_pending_request_and_preserves_history(handoff_ctx, change):
    ctx = handoff_ctx
    issued, record = _invite(ctx)
    assert deliver(ctx, issued)
    if change == "source":
        replacement = _source(ctx, "changed-recovery.txt", b"A changed synthetic recovery plan.")
        intake = ctx.intake
    else:
        from dataclasses import replace
        policy = json.loads(ctx.intake.methodology.json_text)
        policy["version"] = "new-recovery-limit"
        policy["assurance"]["rto_minutes"] = 100
        intake = replace(ctx.intake, methodology=OrganizationMethodology.from_dict(policy))
        replacement = ctx.upload, ctx.receipt
    current = ctx.service.resume(1001)
    saved = ctx.service.save(1001, expected_revision=current.revision,
        draft=encode_draft(intake, (replacement[0],), (replacement[1],)))
    assert saved is not None and _packet(ctx)["followups"] == [record]
    assert ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id) is None
    if change == "source":
        assert ctx.handoff.revoke(ctx.handle, ctx.identity, issued.invitation_id)


def test_captured_followup_cannot_be_marked_imported_before_exact_revision_append(handoff_ctx):
    ctx = handoff_ctx
    issued, _ = _invite(ctx)
    assert deliver(ctx, issued)
    _stage(ctx, issued)
    assert not ctx.handoff.mark_imported(ctx.handle, ctx.identity, issued.invitation_id)
    assert ctx.handoff.list_invitations(ctx.handle, ctx.identity)[0].status == "captured"


def test_oversized_encoded_question_denies_invitation_before_pending_or_custody(handoff_ctx, monkeypatch):
    ctx = handoff_ctx
    saved, record = _request(ctx)
    record["question"] = "\u2603" * 700
    record["request_fingerprint"] = _digest({key: value for key, value in record.items()
                                            if key != "request_fingerprint"})
    # Models a future bounded generator producing valid Unicode text whose
    # canonical ASCII metadata representation exceeds the existing 4 KiB cap.
    monkeypatch.setattr("src.focused_followup.current_followup", lambda *args: record)
    assert ctx.handoff.create(ctx.handle, ctx.identity, saved.revision, "BCP-01", followup=True) is None
    assert ctx.handoff._records == {} and count(ctx) == 1


@pytest.mark.parametrize("callback", ["lease_entry", "authenticate"])
def test_followup_lease_reentrant_revocation_remains_terminal(handoff_ctx, monkeypatch, callback):
    ctx = handoff_ctx
    issued, _ = _invite(ctx)
    store = ctx.vendor.sessions._store
    acknowledgments = []

    def revoke_once():
        if not acknowledgments:
            acknowledgments.append("entered")
            acknowledgments.append(ctx.handoff.revoke(ctx.handle, ctx.identity, issued.invitation_id))

    if callback == "lease_entry":
        original = store.operation_lease

        @contextmanager
        def entering(key):
            revoke_once()
            with original(key):
                yield

        monkeypatch.setattr(store, "operation_lease", entering)
    else:
        original = store.authenticate

        def authenticating(*args):
            revoke_once()
            return original(*args)

        monkeypatch.setattr(store, "authenticate", authenticating)
    assert not deliver(ctx, issued)
    assert acknowledgments == ["entered", True]
    assert ctx.handoff.list_invitations(ctx.handle, ctx.identity)[0].status == "revoked"
    assert ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id) is None and count(ctx) == 1


def test_followup_append_lost_acknowledgment_recovers_own_exact_committed_link(handoff_ctx, monkeypatch):
    ctx = handoff_ctx
    issued, record = _invite(ctx)
    assert deliver(ctx, issued)
    pending, receipt = _stage(ctx, issued)
    original = ctx.service._identity_source._sessions._store.operation_lease

    @contextmanager
    def lost_ack(key):
        with original(key):
            yield
        raise RuntimeError("Synthetic append acknowledgment lost after commit")

    current = ctx.service.resume(1001)
    with monkeypatch.context() as patch:
        patch.setattr(ctx.service._identity_source._sessions._store, "operation_lease", lost_ack)
        assert ctx.service.append_vendor_source(1001, expected_revision=current.revision,
            receipt=receipt, metadata=_metadata(pending)) is None
    latest = ctx.service.resume(1001)
    assert latest.revision == current.revision + 1
    # Own append legitimately made the question stale. Only its exact durable
    # response linkage permits the recovery operation to mark it imported.
    assert PilotWorkspace(ctx.factory, ctx.intake).capture_vendor_submission(
        ctx.handle, ctx.identity, latest.revision, ctx.handoff, issued.invitation_id)
    assert ctx.handoff.list_invitations(ctx.handle, ctx.identity)[0].status == "imported"
    assert count(ctx) == 2


def test_revoked_membership_after_delivery_withholds_focused_capture(handoff_ctx):
    ctx = handoff_ctx
    issued, _ = _invite(ctx)
    assert deliver(ctx, issued)
    with ctx.factory.begin() as session:
        session.execute(update(OrganizationMembership).where(OrganizationMembership.id == 501)
                        .values(status="revoked"))
    assert ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id) is None
    with ctx.handoff.capture_operation(ctx.handle, ctx.identity, issued.invitation_id) as allowed:
        assert not allowed
    assert count(ctx) == 1


@pytest.mark.parametrize("attack", ["extra", "different_requirement", "tampered_question", "downgrade"])
def test_focused_metadata_is_strict_and_cannot_relabel_a_request(handoff_ctx, attack):
    ctx = handoff_ctx
    issued, _ = _invite(ctx)
    assert deliver(ctx, issued)
    pending = ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id)
    metadata = _metadata(pending)
    if attack == "extra":
        metadata["approved"] = True
    elif attack == "different_requirement":
        metadata["requirement_id"] = "ENC-01"
    elif attack == "tampered_question":
        metadata["followup"]["question"] += " Forged."
    else:
        metadata["schema_version"] = 1
    with pytest.raises(ValueError):
        encode_handoff_metadata(metadata)


def test_response_append_and_request_provenance_roll_back_together(handoff_ctx):
    ctx = handoff_ctx
    issued, _ = _invite(ctx)
    assert deliver(ctx, issued)
    pending, receipt = _stage(ctx, issued)
    current = ctx.service.resume(1001)

    def fail_revision(_connection, _cursor, statement, _params, _context, _many):
        if statement.lstrip().upper().startswith("INSERT INTO ") and "synthetic_assessment_revisions" in statement:
            raise RuntimeError("Synthetic revision append rejected")

    event.listen(ctx.engine, "before_cursor_execute", fail_revision)
    try:
        assert ctx.service.append_vendor_source(1001, expected_revision=current.revision,
            receipt=receipt, metadata=_metadata(pending)) is None
    finally:
        event.remove(ctx.engine, "before_cursor_execute", fail_revision)
    assert ctx.service.resume(1001).revision == current.revision
    with ctx.factory() as session:
        assert session.execute(select(func.count()).select_from(SyntheticVendorHandoff)).scalar_one() == 0


def test_postgres_delivery_serializes_new_review_then_capture_rejects_superseded_request(handoff_ctx):
    ctx = handoff_ctx
    if ctx.engine.dialect.name != "postgresql":
        pytest.skip("requires disposable PostgreSQL and independent connections")
    issued, _ = _invite(ctx)
    revision = ctx.service.resume(1001).revision
    held, release, competing, attempted = Event(), Event(), Event(), Event()

    def hold_first_commit(_session):
        if not held.is_set():
            held.set()
            assert release.wait(5), "vendor delivery transaction was not released"

    def observe(execute):
        if competing.is_set() and getattr(execute.statement, "_for_update_arg", None) is not None:
            attempted.set()

    def supersede():
        competing.set()
        return ctx.service.record_review(1001, expected_revision=revision, requirement_id="BCP-01",
            action="Challenge", rationale="A new source review supersedes the focused request.")

    event.listen(ctx.factory, "before_commit", hold_first_commit)
    event.listen(ctx.factory, "do_orm_execute", observe)
    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            delivery = workers.submit(deliver, ctx, issued)
            try:
                assert held.wait(5)
                review = workers.submit(supersede)
                assert attempted.wait(5), "competing review did not reach PostgreSQL row locking"
                assert not review.done(), "competing review bypassed delivery's held authorization locks"
            finally:
                release.set()
            assert delivery.result(timeout=10)
            assert review.result(timeout=10) is not None
    finally:
        release.set()
        event.remove(ctx.factory, "before_commit", hold_first_commit)
        event.remove(ctx.factory, "do_orm_execute", observe)
    assert ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id) is None
    with ctx.handoff.capture_operation(ctx.handle, ctx.identity, issued.invitation_id) as allowed:
        assert not allowed
    assert count(ctx) == 1

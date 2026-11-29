"""Native meaning reviews stay inside fresh SQL/session/custody authority."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
import json
from zipfile import ZipFile

import pytest
from sqlalchemy import select

import src.resumable_assessment as resumable
from src.db import EngagementAccessGrant, OrganizationMembership, SyntheticAssessmentRevision
from src.focused_followup import current_followup
from src.guided_assessment_demo import active_actions
from src.resumable_assessment_state import encode_state, parse_state
from test_resumable_assessment import (
    assessment_ctx, _change, _count, _draft, _login, _saved, _source,
)
from test_focused_handoff import _invite, _metadata, _stage
from test_synthetic_vendor_handoff import handoff_ctx, deliver


def _originals(ctx):
    header = (f"Service: {ctx.intake.service}\nEnvironment: production\n"
              f"Observation date: {ctx.clock[0].date()}\n")
    dr = _source(ctx, "exercise.txt", ("Synthetic DR exercise results\n" + header
        + "Exercise was completed.\nAchieved RTO 210 minutes.\nAchieved RPO 45 minutes.\n"
        + "Identity provider was excluded from the exercise.\n").encode(), kind="test")
    tls = _source(ctx, "scan.txt", ("Synthetic TLS scan results\n" + header
        + "Alternate listener 443: TLS 1.1 enabled.\n").encode(),
        requirements=("ENC-01",), kind="test")
    return dr, tls


def _seed(ctx):
    return _saved(ctx, _draft(ctx, _originals(ctx)))


def _candidate(ctx, requirement="BCP-01", dimension="achieved_rto_minutes"):
    current = ctx.service.resume(1001)
    assert current is not None
    return current, next(item for item in current.report["interpretation_candidates"]
        if item["requirement_id"] == requirement and item["dimension"] == dimension)


def _record(ctx, *, requirement="BCP-01", dimension="achieved_rto_minutes",
            decision="supported", rationale="I checked this meaning against the complete cited synthetic original.", **changes):
    current, candidate = _candidate(ctx, requirement, dimension)
    values = dict(expected_revision=current.revision, requirement_id=requirement,
        bundle_fingerprint=candidate["bundle_fingerprint"], fact_id=candidate["fact_id"],
        fact_fingerprint=candidate["fact_fingerprint"], decision=decision, rationale=rationale,
        confirms_meaning=decision == "supported")
    values.update(changes)
    return ctx.service.record_interpretation(1001, **values)


def _packet(ctx):
    with ctx.factory() as session:
        return parse_state(session.execute(select(SyntheticAssessmentRevision.state_payload)
            .where(SyntheticAssessmentRevision.assessment_id == 1001)
            .order_by(SyntheticAssessmentRevision.revision.desc()).limit(1)).scalar_one())


def test_native_review_survives_fresh_session_and_report_with_server_identity(assessment_ctx):
    ctx = assessment_ctx
    _seed(ctx)
    assert _record(ctx) is not None
    packet = _packet(ctx)
    assert packet["schema_version"] == 3
    record = packet["interpretation_reviews"][0]
    with ctx.factory() as session:
        native = session.execute(select(SyntheticAssessmentRevision)
            .order_by(SyntheticAssessmentRevision.revision.desc()).limit(1)).scalar_one()
        assert record["actor"] == {"issuer": native.issuer, "subject": native.subject, "role": native.effective_role}
        assert record["recorded_at"] == ctx.clock[0].isoformat()
    assert ctx.sessions.revoke(ctx.handle)
    _login(ctx)
    current, candidate = _candidate(ctx)
    assert candidate["status"] == "Confirmed meaning"
    assert current.report["interpretation_reviews"][0]["status"] == "Current"
    assert all(row["outcome"] in ("Needs Review", "Evidence Missing")
               for row in current.report["requirements"])
    assert current.report["risk"]["residual_score"] is None
    assert current.report["review_completion"]["vendor_approved"] is False
    with ZipFile(BytesIO(current.package)) as archive:
        report = json.loads(archive.read("report.json"))
        assert report["interpretation_reviews"] == current.report["interpretation_reviews"]
    assert _packet(ctx)["interpretation_reviews"] == [record]


@pytest.mark.parametrize("changes", [
    {"bundle_fingerprint": "0" * 64}, {"fact_fingerprint": "0" * 64},
    {"fact_id": "invented-candidate"}, {"requirement_id": "ENC-01"},
    {"confirms_meaning": False}, {"confirms_meaning": "yes"},
    {"decision": "Met"}, {"rationale": ""}, {"expected_revision": 0},
])
def test_forged_or_stale_comparison_inputs_do_not_append(assessment_ctx, changes):
    ctx = assessment_ctx
    _seed(ctx)
    before = _count(ctx)
    assert _record(ctx, **changes) is None
    assert _count(ctx) == before


@pytest.mark.parametrize("decision", ["unsupported", "ambiguous"])
def test_challenge_changes_focused_question_and_cannot_be_reconfirmed(assessment_ctx, decision):
    ctx = assessment_ctx
    _seed(ctx)
    assert _record(ctx, decision=decision) is not None
    current = ctx.service.resume(1001)
    draft = next(item for item in current.report["focused_followup_drafts"]
                 if item["requirement_id"] == "BCP-01")
    assert draft["dimensions"] == ["interpretation_review"]
    assert "achieved_rto_minutes" in draft["question"]
    assert any("Achieved RTO 210" in item["quote"] for item in draft["citations"])
    before = _count(ctx)
    assert _record(ctx) is None
    assert _count(ctx) == before
    assert ctx.service.request_followup(1001, expected_revision=current.revision,
        requirement_id="BCP-01", draft_fingerprint=draft["fingerprint"],
        rationale="Resolve the disputed achieved objective before relying on it.",
        confirms_insufficiency=True) is not None
    resumed = ctx.service.resume(1001)
    assert current_followup(resumed.model, resumed.actions, _packet(ctx)["followups"], "BCP-01") is not None
    assert _packet(ctx)["schema_version"] == 3


def test_meaning_change_stales_affected_action_and_completion_preserving_unrelated_review(assessment_ctx):
    ctx = assessment_ctx
    _seed(ctx)
    for requirement in ("ENC-01", "BCP-01"):
        current = ctx.service.resume(1001)
        assert ctx.service.record_review(1001, expected_revision=current.revision, requirement_id=requirement,
            action="Challenge", rationale="A source-bound draft discussion remains unresolved.") is not None
    current = ctx.service.resume(1001)
    assert ctx.service.finish(1001, expected_revision=current.revision) is not None
    historical = deepcopy(_packet(ctx)["completion"])
    assert _record(ctx) is not None
    current = ctx.service.resume(1001)
    assert current.completion is None and current.completion_stale
    assert _packet(ctx)["completion"] == historical
    assert {action.requirement_id for action in active_actions(current.model, current.actions)} == {"ENC-01"}


def test_save_preserves_native_history_but_cannot_import_a_forged_review_ledger(assessment_ctx):
    ctx = assessment_ctx
    sources = _originals(ctx)
    _saved(ctx, _draft(ctx, sources))
    assert _record(ctx) is not None
    history = deepcopy(_packet(ctx)["interpretation_reviews"])
    current = ctx.service.resume(1001)
    forged = parse_state(_draft(ctx, sources))
    forged.update(schema_version=3, followups=[], interpretation_reviews=history)
    before = _count(ctx)
    assert ctx.service.save(1001, expected_revision=current.revision, draft=encode_state(forged)) is None
    assert _count(ctx) == before
    assert ctx.service.save(1001, expected_revision=current.revision, draft=_draft(ctx, sources)) is not None
    assert _packet(ctx)["interpretation_reviews"] == history
    assert ctx.service.resume(1001).report["interpretation_reviews"][0]["status"] == "Current"


@pytest.mark.parametrize("model,identifier,changes", [
    (OrganizationMembership, 501, {"status": "revoked"}),
    (EngagementAccessGrant, 701, {"status": "revoked"}),
])
def test_authority_revocation_denies_meaning_review(assessment_ctx, model, identifier, changes):
    ctx = assessment_ctx
    _seed(ctx)
    _, candidate = _candidate(ctx)
    before = _count(ctx)
    _change(ctx, model, identifier, **changes)
    assert ctx.service.record_interpretation(1001, expected_revision=1, requirement_id="BCP-01",
        bundle_fingerprint=candidate["bundle_fingerprint"], fact_id=candidate["fact_id"],
        fact_fingerprint=candidate["fact_fingerprint"], decision="supported", rationale="Old form is no authority.",
        confirms_meaning=True) is None
    assert _count(ctx) == before


@pytest.mark.parametrize("assessment_id", [1002, 2001])
def test_sibling_and_other_tenant_cannot_reuse_displayed_interpretation(assessment_ctx, assessment_id):
    ctx = assessment_ctx
    _seed(ctx)
    current, candidate = _candidate(ctx)
    before = _count(ctx)
    assert ctx.service.record_interpretation(assessment_id, expected_revision=current.revision,
        requirement_id="BCP-01", bundle_fingerprint=candidate["bundle_fingerprint"],
        fact_id=candidate["fact_id"], fact_fingerprint=candidate["fact_fingerprint"],
        decision="supported", rationale="A displayed candidate is not tenant authority.",
        confirms_meaning=True) is None
    assert _count(ctx) == before


def test_reentrant_authority_change_after_meaning_materialization_rolls_back(assessment_ctx, monkeypatch):
    ctx = assessment_ctx
    _seed(ctx)
    before = _count(ctx)
    native = resumable.record_interpretation

    def revoke_after(*args, **kwargs):
        result = native(*args, **kwargs)
        assert ctx.sessions.revoke(ctx.handle)
        return result

    monkeypatch.setattr(resumable, "record_interpretation", revoke_after)
    assert _record(ctx) is None
    assert _count(ctx) == before


def test_same_revision_concurrent_meaning_commands_commit_once(assessment_ctx):
    ctx = assessment_ctx
    _seed(ctx)
    current, candidate = _candidate(ctx)
    values = dict(expected_revision=current.revision, requirement_id="BCP-01",
        bundle_fingerprint=candidate["bundle_fingerprint"], fact_id=candidate["fact_id"],
        fact_fingerprint=candidate["fact_fingerprint"], decision="supported",
        rationale="Concurrent source meaning review.", confirms_meaning=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: ctx.service.record_interpretation(1001, **values), range(2)))
    assert sum(result is not None for result in results) == 1
    assert _count(ctx) == 2 and len(_packet(ctx)["interpretation_reviews"]) == 1


def _handoff_sources(ctx):
    sources = ((ctx.upload, ctx.receipt), *_originals(ctx))
    current = ctx.service.resume(1001)
    assert ctx.service.save(1001, expected_revision=current.revision, draft=_draft(ctx, sources)) is not None


@pytest.mark.parametrize("boundary", ["delivery", "capture", "append"])
def test_changed_meaning_invalidates_focused_request_at_each_vendor_boundary(handoff_ctx, boundary):
    ctx = handoff_ctx
    _handoff_sources(ctx)
    issued, _ = _invite(ctx)
    if boundary != "delivery":
        assert deliver(ctx, issued)
    if boundary == "append":
        pending, receipt = _stage(ctx, issued)
    assert _record(ctx, decision="ambiguous") is not None
    if boundary == "delivery":
        assert not deliver(ctx, issued)
        assert not deliver(ctx, issued)  # A failed one-use claim is terminal.
    elif boundary == "capture":
        assert ctx.handoff.get_pending(ctx.handle, ctx.identity, issued.invitation_id) is None
    else:
        current = ctx.service.resume(1001)
        assert ctx.service.append_vendor_source(1001, expected_revision=current.revision,
            receipt=receipt, metadata=_metadata(pending)) is None
    if boundary != "delivery":
        assert ctx.handoff.revoke(ctx.handle, ctx.identity, issued.invitation_id)


def test_unrelated_meaning_review_preserves_focused_request_and_vendor_delivery(handoff_ctx):
    ctx = handoff_ctx
    _handoff_sources(ctx)
    issued, record = _invite(ctx)
    assert _record(ctx, requirement="ENC-01", dimension="enabled_version") is not None
    current = ctx.service.resume(1001)
    assert current_followup(current.model, current.actions, _packet(ctx)["followups"], "BCP-01") == record
    assert deliver(ctx, issued)

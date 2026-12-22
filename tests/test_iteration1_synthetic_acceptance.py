"""Iteration 1 private synthetic pilot: one accountable, source-bound release journey.

This verifies development-only behavior; it does not establish production
assurance, real vendor access, field accuracy, or governed risk approval.
"""
from io import BytesIO
from hashlib import sha256
from html import escape
import json
from zipfile import ZipFile

from test_focused_vendor_journey import (
    _assert_export, _deliver, _invite, _record_request,
    _saved, _seed, vendor_pilot,
)
from test_resumable_assessment import assessment_ctx  # fixture dependency for vendor_pilot
from test_synthetic_analyst_pilot import _Forms
from test_synthetic_vendor_journey import _vendor_login


def test_iteration1_single_journey_exception_gap_focused_response_resume_export(vendor_pilot):
    pilot = vendor_pilot
    _, originals = _seed(pilot)
    before = _saved(pilot)
    assert before.report["risk"]["approved_risk"] is False
    assert before.report["risk"]["residual_score"] is None
    assert any(row["requirement_id"] == "BCP-01" and
               row["outcome"] in ("Needs Review", "Evidence Missing")
               for row in before.report["requirements"])

    # One vendor response supplies adverse TLS + DR operating evidence.
    _vendor_login(pilot.vendor)
    for requirement, filename in (
        ("ENC-01", "vendor-tls-scan.txt"),
        ("BCP-01", "vendor-dr-test.txt"),
    ):
        invitation, _ = _invite(pilot, requirement)
        _deliver(pilot, invitation, filename, originals[filename])
    reviewed = _saved(pilot)
    assessments = {x["requirement_id"]: x for x in reviewed.report["assessment_context"]["evaluations"]}
    tls = assessments["ENC-01"]
    dr = assessments["BCP-01"]
    assert any(f["eligible_for_preview"] and f["direction"] == "adverse" and
               f["value"] == 11 and f["subject"] == "listener 9443" for f in tls["facts"])
    assert any(f["dimension"] == "achieved_rto_minutes" and f["eligible_for_preview"]
               for f in dr["facts"])
    assert all(not f["confirmed"] for a in assessments.values() for f in a["facts"])

    # Capture a documented analyst finding; it must not become a control approval.
    fields = _Forms(pilot.client.request("GET", "/").body).forms["/review"]
    fields.update(requirement_id="ENC-01", action="Create Finding",
                  rationale="Review the source-cited TLS 1.1 alternate listener against policy.")
    assert pilot.client.request("POST", "/review", fields=fields, follow=True).status == 200

    # The DR exercise supplies completion, RTO, and RPO: request uncovered
    # identity-provider/dependency scope, not duplicate achieved metrics.
    _record_request(pilot)
    report = _saved(pilot).report
    request, = report["focused_followups"]
    assert request["status"] == "Current"
    assert "RTO" not in request["question"] and "RPO" not in request["question"]
    assert any(word in request["question"].lower() for word in ("scope", "dependenc", "exclud"))
    assert report["risk"]["residual_score"] is None
    assert report["review_completion"]["vendor_approved"] is False

    # Record a real provisional completion so an unfinished review cannot
    # satisfy the stale-completion check when the response arrives.
    initial_finish = _Forms(pilot.client.request("GET", "/").body).forms["/finish"]
    assert pilot.client.request("POST", "/finish", fields=initial_finish, follow=True).status == 200
    initial = _saved(pilot)
    assert initial.completion is not None and not initial.completion_stale
    prior_fingerprint = initial.completion.fingerprint
    assert initial.report["review_completion"]["snapshot_fingerprint"] == prior_fingerprint
    assert initial.report["review_completion"]["vendor_approved"] is False

    # A separate vendor identity answers the precise current question.
    invitation, invitation_page = _invite(pilot, "BCP-01", focused=True)
    assert escape(request["question"], quote=True).encode() in invitation_page.body
    _deliver(pilot, invitation, "vendor-dr-response.txt", originals["vendor-dr-response.txt"])
    updated = _saved(pilot)
    assert updated.completion is None
    assert updated.completion_stale is True
    assert updated.report["persistence"]["historical_completion"]["fingerprint"] == prior_fingerprint
    assert updated.report["review_completion"]["completed_at"] is None
    assert updated.report["review_completion"]["snapshot_fingerprint"] is None
    assert updated.report["focused_followups"][0]["status"] == "Stale context"

    # Finish only a *provisional* review and prove durable resume/export.
    page = pilot.client.request("GET", "/")
    finish = _Forms(page.body).forms["/finish"]
    assert pilot.client.request("POST", "/finish", fields=finish, follow=True).status == 200
    logout = _Forms(pilot.client.request("GET", "/").body).forms["/logout"]
    assert pilot.client.request("POST", "/logout", fields=logout, follow=True).status == 200
    pilot.client.login()
    response = pilot.client.request("GET", "/download.zip")
    assert response.status == 200
    finished = _assert_export(response.body, originals, request["question"], invitation)
    assert finished["review_completion"]["completed_at"] is not None
    assert finished["review_completion"]["snapshot_fingerprint"]
    assert finished["review_completion"]["snapshot_fingerprint"] != prior_fingerprint
    assert finished["persistence"]["completion_stale"] is False
    assert finished["review_completion"]["risk_accepted"] is False
    assert finished["review_completion"]["technical_facts_confirmed_by_completion"] is False
    assert finished["risk"]["approved_risk"] is False
    assert finished["risk"]["residual_score"] is None
    assert finished["review_completion"]["vendor_approved"] is False
    assert all(x["outcome"] in ("Needs Review", "Evidence Missing")
               for x in finished["requirements"])
    with ZipFile(BytesIO(response.body)) as archive:
        assert all(archive.read(item["archive_path"]) == originals[item["filename"]]
                   and item["sha256"] == sha256(originals[item["filename"]]).hexdigest()
                   for item in json.loads(archive.read("manifest.json"))["artifacts"])

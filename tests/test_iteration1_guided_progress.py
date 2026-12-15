"""Read-only progress guidance: authoritative report fields, no new decisions."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from src.synthetic_analyst_workspace import _pilot_progress


def _resumed(*, actions=(), requests=(), completed=False, stale=False, re_review=()):
    report = {
        "analyst_actions": list(actions),
        "focused_followups": list(requests),
        "focused_followup_re_review_required": list(re_review),
        "review_completion": {"completed_at": "2026-12-14T12:00:00Z" if completed else None},
    }
    return SimpleNamespace(report=report, completion_stale=stale)


@pytest.mark.parametrize(("result", "expected"), [
    (None, "Attach synthetic evidence and save"),
    (_resumed(), "Inspect cited evidence and gaps"),
    (_resumed(requests=({"status": "Current"},)), "Review the current focused question"),
    (_resumed(requests=({"status": "Stale context"},)), "Inspect cited evidence and gaps"),
    (_resumed(completed=True), "Download the assessment package"),
    (_resumed(completed=True, stale=True), "Review changed evidence"),
    (_resumed(completed=True, re_review=("BCP-01",)), "Review changed evidence"),
])
def test_guided_progress_uses_server_report_without_changing_it(result, expected):
    before = deepcopy(result.report) if result is not None else None
    markup = _pilot_progress(result)
    assert '<section id="pilot-progress" aria-label="Assessment progress">' in markup
    assert expected in markup
    assert "This is not a vendor or risk approval" in markup or "It does not approve a vendor" in markup
    assert 'action="/' not in markup and "<form" not in markup
    if result is not None:
        assert result.report == before


def test_guided_progress_does_not_upgrade_an_incomplete_or_stale_review():
    result = _resumed(completed=True, stale=True, requests=({"status": "Current"},))
    markup = _pilot_progress(result)
    assert "Review changed evidence" in markup
    assert "Download the assessment package. This is not" not in markup
    assert "accept risk" in markup

# M7-Q1: synthetic evidence-to-question quality gate

**State:** candidate feature-branch regression gate; not human-adjudicated accuracy evidence or a production release.

## Intent

Protect the existing M7 question-generation behavior against regressions that
(a) request already supplied technical dimensions, (b) combine evidence from
different endpoints or DR exercises, (c) suppress explicit adverse candidate
statements, (d) fabricate source citations, or (e) turn draft review into
authoritative control, vendor, or residual-risk approval.

This is deliberately a **small test-only slice**. It does not change
`src/focused_followup.py`, any application evaluator, policy, database,
authentication, risk model, vendor channel, original M5C holdout, or sealed M6
review execution. It uses the same synthetic source factories and active
requirements as `tests/test_focused_followup.py`.

## Coverage and qualitative quality contract

`tests/test_m7_q1_evidence_question_quality.py` builds seven author-defined
TLS/DR source scenarios and checks each proposed dimension, selected question
phrases, absence of unnecessary re-requests, exact original quotation/location
and fingerprint, uncertainty, captured policy version, and no silent mutations.
An eighth no-evidence path protects nonapproval semantics. Another test
protects case IDs and cross-domain coverage.

Scenarios:

1. Enabled below-policy TLS on an alternate listener is surfaced.
2. A single listener's configuration and scan do not trigger redundant protocol
   questions; remaining endpoint inventory is requested.
3. Configuration and scan for different listeners cannot be stitched.
4. DR policy objectives are not mistaken for completed operating tests.
5. Achieved RTO/RPO on one exercise do not get re-requested.
6. Excluded DR dependencies remain a coverage question.
7. Metrics in two distinct exercise originals are not combined.
8. No evidence cannot produce approval or authoritative residual risk.

The separate pre-existing browser regression
`tests/test_focused_vendor_journey.py` still owns the actual HTTPS/two-profile
vendor response, explicit capture, invalidation, re-review, original-byte ZIP
and fresh-login assertions. Keep it in full CI; do not duplicate a browser stack
in this quality-only slice.

## M5C and M6 relationship

- The frozen `benchmarks/m5c_holdout_v1.json` is *not modified*. It remains
  a separate typed extraction/exception baseline; these seven authored cases
  are not a statistically independent benchmark.
- M6's standalone provisional analyst-quality scoring/reviewer protocol on
  draft PRs #39–#43 is a **reference**, not merged or represented here as
  adjudicated gold. Its synthetic provisional labels and sealed original
  AI outputs remain untouched.
- No observed analyst time, real vendor question reductions, field accuracy,
  TPRM adjudication or real-world recall is claimed from these tests.

## Required verification before review/merge

From a fresh checkout of the exact feature-branch head, with the configured
synthetic-only test environment:

```bash
python -m py_compile app.py tests/test_m7_q1_evidence_question_quality.py
pytest -q tests/test_m7_q1_evidence_question_quality.py tests/test_focused_followup.py
LMA_REQUIRE_BROWSER_TESTS=1 pytest -q tests/test_focused_vendor_journey.py
DATABASE_URL=sqlite:///:memory: pytest -q
git diff --check main...HEAD
git diff --stat main...HEAD
git diff main...HEAD
```

Confirm the hosted GitHub Actions **Unit tests** and **PostgreSQL compatibility**
jobs on the final PR head, including required Chromium tests. The quality case
set is intentionally authored and narrow; any unexpected mismatch requires
reviewing the evidence meaning before changing expected labels. Never weaken
an assertion merely to make CI green. Review the full diff and obtain a
separate code/security review before owner-controlled merge.

## Explicit release boundary

Leave the PR as draft/unmerged until the owner reviews results. This gate
does not establish production readiness or human quality validation. The next
independent study should adjudicate real analyst interpretations and observe
question necessity, avoiding product-marketing claims based on scripted cases.

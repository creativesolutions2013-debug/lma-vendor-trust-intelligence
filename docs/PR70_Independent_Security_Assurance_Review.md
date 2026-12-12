# Independent PR #70 security assurance challenge

Reviewed repository: `creativesolutions2013-debug/lma-vendor-trust-intelligence`.
Reviewed commit: `fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446`, the combined #68/#69 integration.
Comparison base: `ebaf8f3599b12e9fbd88ea4f8f21917a75469638`.

**Disposition: request changes at the reviewed commit.** Five material P2 findings
are ranked below by assurance impact. None is an observed automatic approval or
authoritative risk mutation. The fixes belong on
`feature/pr70-independent-assurance-fixes`, targeting PR #70's
`feature/m7-integrated-evidence-quality` branch. Any subsequent acceptance is for
synthetic development use only.

## Independence and method

Used a fresh clone and separate virtual environment, verified the requested SHA,
and retained an untouched detached worktree for reproductions. The author's
quality reports and prior conclusions were not used as review evidence. Read the
implementation, applicable repository guidance, workflow and tests directly.
All new inputs are synthetic; no external AI calls or confidential vendor files
were used. The original benchmark fixtures were preserved byte-for-byte.

The original focused Q1/Q2 suites passed **86 tests**, while a first independent
challenge batch produced **8 failures and 2 passing negative controls**. Thus a
green authored suite did not establish the challenged properties. These defects
are inherited from the comparison base and remain present in the combined PR;
the report does not attribute their introduction to #68 or #69.

The final independent suite contains **70 cases** including boundary,
negative-control and upload-order variants. It produces **52 failures and 18
passes** against the untouched reviewed commit, and **70 passes** with the fixes.

## 1. P2 — Simple DR durations discard additive recovery time

Original code: [upload_evaluation.py:602](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/upload_evaluation.py#L602)
yields a resolved simple duration with no uncertainty, while
[upload_evaluation.py:574](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/upload_evaluation.py#L574)
applies additive-duration qualification only to compound durations.
[focused_followup.py:272](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/focused_followup.py#L272)
then treats the affected objective as already supplied.

Reproduction: attach a current, in-scope `DR exercise results` original with
`Recovery exercise completed.` and
`Achieved RTO 4 hours; restoration required an additional 60 minutes for RTO.`
Against a 240-minute customer maximum, the original emits eligible supporting
RTO=240 and omits RTO from the focused request. The retained quotation describes
additional recovery time that can put the result above the threshold. The same
problem affects coordinated RPO and period-separated continuations.

Smallest fix: reuse the existing additive-duration guard for simple metrics and
pass explicit metric identity for coordinated RTO/RPO. Preserve the scalar and
full quotation as unconfirmed candidates, exclude qualified metrics from the
preview, and ask for clarification of the complete achieved metric. Do not
silently compute an authoritative total from ambiguous prose.

Regression: `tests/test_pr70_dr_duration_challenge.py` covers typed/untyped
originals, separate and coordinated objectives, 239/240/241-minute boundaries,
metric-specific addenda, negative qualifications, unrelated continuations and
exact source bindings.

## 2. P2 — Standalone qualifications lose their binding to technical claims

Original code: [upload_evaluation.py:193](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/upload_evaluation.py#L193)
qualifies only the enclosing source line.
[upload_evaluation.py:302](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/upload_evaluation.py#L302)
does not preserve qualification headings across lines, although
[upload_evaluation.py:337](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/upload_evaluation.py#L337)
already recognizes illustrative and environment qualifications inline.

Reproduction: in a current typed DR original, change
`Example: Achieved RTO 900 minutes.` to `Example:` followed by a newline and
`Achieved RTO 900 minutes.` Only the line break changes. The inline claim abstains,
but the standalone-heading version becomes an eligible production exception and
a corrective vendor request. TLS 1.1 claims and `Hypothetical:` or
`Test environment results:` headings reproduce the same loss of context. With
passing values the same error can supply unsupported operating candidates.

Smallest fix: recognize only bounded explicit illustrative/out-of-scope headings,
retain their exact context citations, and mark that original's candidate extraction
incomplete pending manual section binding. Abstain for the entire original
because section termination is unknown. Do not infer which subsequent statements
resume actual production results. The analyst-only incomplete-source path handles
the review; eligible adverse findings in other originals retain first triage.

Regression: `tests/test_pr70_section_context_challenge.py` checks TLS/DR, explicit
illustrative and environment headings, exact retained context, analyst routing,
and actual assessed-environment controls. This does not add general section or
arbitrary-document understanding.

## 3. P2 — The citation cap displaces distinct adverse and opposing accounts

Original code: [focused_followup.py:77](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/focused_followup.py#L77)
sorts eligible adverse facts first, but
[focused_followup.py:88](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/focused_followup.py#L88)
deduplicates by location and quote and stops at 32. Repeated text on different
source lines consumes distinct slots.

Reproduction A: first typed original contains 35 lines of
`Achieved RTO 300 minutes.` A second contains
`Billing dependency was excluded from the recovery exercise.` The question
refers to the "cited" excluded dependencies but its only exclusion quotation is
absent from all 32 citations.

Reproduction B: replace the second original with `Achieved RTO 120 minutes.` The
draft requests reconciliation of conflicting cited statements, while every
citation shows the adverse original. There is no truncation warning. Full
originals and evaluation facts survive elsewhere; the defect is in the bounded
decision-support surface, not byte custody.

Smallest fix: after exact provenance validation, select representatives of
distinct sources, dimensions and opposing directions before repeated meanings;
retain the leading eligible adverse quotation. Keep the 32-item cap and expose
the omitted count in JSON, the analyst page and exported HTML. Preserve existing
ordering when no truncation is needed.

Regression: `tests/test_pr70_citation_challenge.py` covers both upload orders,
adverse-dimension displacement, the opposing account, and explicit overflow
disclosure for 40 distinct adverse TLS endpoints. It checks exact quotation,
location, fingerprint and unconfirmed status.

## 4. P2 — Parser exhaustion becomes a duplicate vendor request

Original code: [focused_followup.py:309](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/focused_followup.py#L309)
gives internal extraction incompleteness precedence over source validation and
retains `action=vendor_followup`.

Reproduction: supply a complete, current original containing 130 achieved-RTO
claims. The 128-fact limit is reached. The draft asks the vendor to provide a
"complete, current, in-scope technical original" that is already retained, and
`record_followup` accepts this request after the ordinary insufficiency check.
Repeated context or a line exceeding 2,000 characters produces the same routing
mistake. An extractor limitation establishes neither a missing document nor a
failed control.

Smallest fix: route incomplete extraction to `analyst_source_validation`, require
manual review of the full retained original, and use the existing server-side
guard to prevent recording it as a focused vendor request. Additional evidence
may be requested only after an actual information gap is identified. An eligible
adverse finding in another original retains the leading threshold-triage wording.

Regression: the six parser-budget cases in
`tests/test_pr70_followup_boundary_challenge.py` cover typed and untyped
originals, retained bytes, server rejection, absence of the vendor-request form,
and unchanged risk/approval state.

## 5. P2 — Different dated passing DR measurements become correction requests

Original code: [dr_assurance.py:55](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/dr_assurance.py#L55)
groups metrics by dimension and service subject across exercise dates.
[focused_followup.py:330](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/fa95ad3ad5eff4f0b0c243dd2c356249cf4a1446/src/focused_followup.py#L330)
turns any resulting conflict into a vendor correction request.

Reproduction: attach current October and November completed exercise records
with RTO/RPO=30/5 and 35/6 minutes, respectively. Both are below the customer's
240/60-minute limits. The draft requests reconciliation of "conflicting cited
technical statements" and a dated correction, although normal measurements from
different exercises can differ without contradicting each other.

Smallest fix: keep the cautious evaluator preview, but route differing eligible
supporting metric values from distinct source-stated dates to analyst exercise
binding before a vendor correction request. Do not infer that exercises are
identical, distinct, complete or compliant. Same-date contradictions, multiple
different values within one original and adverse evidence keep their existing
triage path. The underlying evaluator still lacks complete exercise identity;
this fix prevents an unsupported vendor request without broadening assurance.

Regression: the dated-metric and negative-control cases in
`tests/test_pr70_followup_boundary_challenge.py` cover analyst routing, server
rejection, same-record contradictions, adverse metrics/exclusions and source-kind
validation priority.

## Other challenged boundaries

| Requested challenge | Result and limit |
| --- | --- |
| TLS/DR against customer thresholds | Defects #1 and #2 reproduced; TLS threshold changes and adverse endpoint comparisons remain provisional and customer-bound in the exercised cases. |
| Missing, incorrect or displaced citations | Displacement reproduced in #3; retained citations tested against original segments, fingerprints and locations. No fabricated citation observed. |
| Adverse evidence and 32-citation cap | Distinct adverse and opposing accounts now represented before repetition; unavoidable overflow is disclosed. Full originals remain required for review. |
| Unsupported source becomes operating proof | Explicit illustrative/out-of-scope claims gained eligibility in #2; fixed by conservative source abstention. Untyped claims remain ineligible, unconfirmed and analyst-only. Neither a genre heading nor uploader metadata verifies operation. |
| Missing evidence becomes failure | Not observed as an authoritative result. Empty evidence remains Evidence Missing; parser inability no longer creates a vendor document gap (#4). |
| Duplicate/unnecessary questions | Reproduced in #4 and #5 and addressed narrowly. |
| Analyst validation becomes vendor request or approval | Parser-boundary conversion reproduced in #4. Fixed actions cannot be recorded through the focused request path. No automatic control/vendor/risk approval observed. |

## Reproduction and validation

From a checkout of the fix branch, install `requirements.txt`, `pytest` and the
workflow's Playwright version in an isolated environment, with Chromium available.
Compile before running tests:

```sh
python -m compileall -q app.py src tests migrations
DATABASE_URL=sqlite:///:memory: python -m pytest -q tests/test_pr70_citation_challenge.py tests/test_pr70_dr_duration_challenge.py tests/test_pr70_followup_boundary_challenge.py tests/test_pr70_section_context_challenge.py
DATABASE_URL=sqlite:///:memory: LMA_REQUIRE_BROWSER_TESTS=1 python -m pytest -q
```

The new tests generate their own originals; no benchmark input needs editing.
To reproduce the original failures, copy only these four new test modules into
a temporary directory, then run them against the untouched reviewed checkout
with its `pytest.ini` and `PYTHONPATH`, after compilation.

Observed validation:

- Untouched exact commit: full SQLite suite with required browser tests enabled,
  **3,342 passed, 228 skipped**; the skips are backend-specific cases. The warnings
  concern the existing Alembic `path_separator` configuration.
- Untouched exact commit: new independent challenge suite, **52 failed, 18 passed**.
- Fix branch: compile completed before pytest; independent suite, **70 passed**.
- `git diff --check` passed; the diff contains no changes under `tests/fixtures`.

Both complete workflow jobs, **Unit tests** and **PostgreSQL compatibility**, are
required on the fix PR. They include authenticated browser journeys, migration
and schema checks, full suites, and the descriptive M5C holdout. Final exact-head
check results are linked from the draft PR and the accompanying review response.
The holdout is descriptive and does not establish real-world accuracy.

The fix also adds PR #70's branch to the workflow's target filter so the stacked
draft receives both CI jobs, and compiles/runs the new challenge suite in both.
Extractor/generator versions are advanced so historical drafts cannot silently
reuse changed interpretations. No PR was merged; main and source PR branches
were not modified.

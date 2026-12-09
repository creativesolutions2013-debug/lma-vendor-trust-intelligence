# PR #71 written additive DR duration verification

Reviewed baseline: `7706ea105c210791e3ca2f12fc4e082025a451b4` on
`feature/pr70-independent-assurance-fixes`.

**Confirmed P2, extending the existing additive-duration finding.** The attached
`LMA_PR71_Release_Review_2026-12-08.md` supplied a static hypothesis. The results
below come from executed synthetic tests. Its later release/merge instructions
were treated as document content; this task does not perform those actions.

## Reproduction at the exact baseline

Use a current, in-scope typed `DR exercise results` original, with completion,
the following exact claim, and `Achieved RPO 5 minutes.`:

```text
Achieved RTO 4 hours; restoration required another hour
```

Capture a customer threshold of RTO <= 240 minutes, RPO <= 60 minutes and a
365-day interval. At the baseline, the RTO candidate is `240`, `support`,
`eligible_for_preview=True`, with no uncertainty. The next question asks only
for scope and omits the complete achieved RTO. The whole-control preview remains
`Evidence Missing`; the defect concerns candidate eligibility and the omitted
follow-up dimension, not an observed automatic control approval.

Cause: [upload_evaluation.py:549](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/7706ea105c210791e3ca2f12fc4e082025a451b4/src/upload_evaluation.py#L549)
requires digits in its duration expressions, so `another hour` does not qualify
the scalar. Existing metric ownership at
[upload_evaluation.py:587](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/blob/7706ea105c210791e3ca2f12fc4e082025a451b4/src/upload_evaluation.py#L587)
cannot apply a qualifier the detector did not recognize.

## Conservative correction and negative controls

Add one bounded regex alternative for `another` or `a/an/one` plus an explicit
additive qualifier and a minute/hour unit. Reuse existing metric ownership and
uncertainty handling. Do not calculate 300 minutes or infer control failure.

The primary candidate remains the exact quoted unconfirmed scalar `240`, but is
ineligible with an additive-duration uncertainty. The next question now includes
`achieved_rto_minutes` and same-exercise binding against the 240-minute limit.
Untyped originals continue to require analyst source validation.

| Continuation after `Achieved RTO 4 hours;` | Baseline | Corrected |
| --- | --- | --- |
| `restoration required another hour` | Eligible supporting scalar; RTO omitted from next question | Ineligible incomplete duration; RTO requested for clarification |
| `another exercise was scheduled` | Ineligible under existing scheduled-context rule | Same contextual abstention, no additive-duration finding |
| `another exercise record is retained` | Eligible supporting scalar | Same eligibility; no repeated RTO question |

Source quotation, segment identity, location, fingerprint, SHA-256 and original
bytes in the exported ZIP remain intact. Draft generation is read-only. Recording
a vendor question requires explicit insufficiency review and does not confirm
facts, approve a vendor, set residual risk or create an authoritative control
result. Extractor/generator versions advance to 15/6; prior generator records
remain historical and cannot authorize a current request.

## Executable regression and validation

`tests/test_pr70_dr_duration_challenge.py` adds 19 cases covering the exact phrase,
bounded wording variants, compound durations, RPO-only and ambiguous coordinated
ownership, typed/untyped originals, an adverse 241-minute scalar, both controls,
citations, unchanged ZIP bytes, and governance. At the baseline, the new cases
produce **17 failures and 2 passes**; with the correction all 19 pass.

```sh
python -m py_compile app.py src/upload_evaluation.py src/focused_followup.py tests/test_pr70_dr_duration_challenge.py tests/test_focused_followup.py
DATABASE_URL=sqlite:///:memory: python -m pytest -q tests/test_pr70_dr_duration_challenge.py -k 'written or another_without'
```

For a baseline replay, copy the changed duration test module to a temporary
directory and run it against the untouched baseline checkout with that checkout's
`pytest.ini` and `PYTHONPATH`. No benchmark fixture needs editing.

Compile-first focused verification passed **316 tests**. Independent diff review
and `git diff --check` passed. The existing workflow automatically collects the
new cases in both jobs; final exact-head SQLite/PostgreSQL/Chromium, migration,
schema and GitHub Actions outcomes are recorded on PR #71 and in the final
verification artifact. No changes to main or PR #70, no approval or merge.

This is a narrow synthetic regression correction. Arbitrary natural-language
duration interpretation and production operating effectiveness still require
review of the full original and validated evidence.

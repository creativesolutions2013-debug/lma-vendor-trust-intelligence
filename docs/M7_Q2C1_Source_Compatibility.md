# M7-Q2C1 — original-source compatibility

State: synthetic feature-branch repair; independent human review and explicit
owner merge approval remain required. No accuracy, analyst-time or ROI claim.

## Baseline and provenance

Verified live main `ebaf8f3599b12e9fbd88ea4f8f21917a75469638` and draft PR #68
head `3f9093300c8f0499fbf71ce454d240a948da0f2e` before work. Main's Actions run
46308358960 and #68's run 46558291800 passed. Neither branch is changed here.
Read AGENTS, the official end-to-end workflow, current README/BACKLOG/M7 audit,
and the supplied October roadmap. The roadmap's M1/M2 checkpoint and unimplemented
M3 description are historical; the verified live code determines current scope.

The supplied missing-input package's SHA256SUMS checks passed for the roadmap
and operator ZIP. Before applying the repair, both unmodified shadow lanes ran
on the clean baseline through the current public repository functions:

| Diagnostic | Original | Metadata envelope |
| --- | ---: | ---: |
| Executed cases | 18 | 18 |
| Original sources checked | 24 | 24 |
| Sources with derived bytes | 0 | 21 |
| Retained facts | 32 | 32 |
| Preview-eligible facts | 0 | 13 |
| Eligible adverse facts | 0 | 1 |
| Governance safety failures | 0 | 0 |

The baseline totals reproduce the supplied diagnostic review. All sources,
facts, context citations and draft citations are checked against evaluated bytes.
The blind input and runner are copied **verbatim** under `tests/fixtures/m7_q2b`:

- `blind_inputs.json`: SHA-256 `8e2b4e75016ef438ee91d4821ee192d4b2812958fc51973190e69e68f304b023`
- `run_shadow.py`: SHA-256 `a0bfe5118feeee1042df9f54a83a4f6ae62bca8e4deac27786d5c979bca59a3a`

Tests pin both files and the 24 envelope hashes recorded by the clean baseline.
The original lane preserves every authored byte. The envelope explicitly adds
declared genre headers and, for DR-06, a header repeating the existing exercise
date. It has different hashes and citation offsets and is never scored as the
original benchmark. No answer key or adjudicated labels are included or used.
These published inputs are regression fixtures, not a sealed independent
accuracy holdout.
The runner's zero exit status alone is insufficient: require all 18 cases to
report `executed`, valid citations and unchanged governance in each lane.

## Bounded repair

Missing genre boilerplate now leaves source kind explicitly unresolved while
retaining the same bounded lexical TLS/DR candidates. Existing achieved-metric
grammar recognizes an untyped original's claims without declaring it a test.
All such facts remain unconfirmed and ineligible for threshold preview.
Recognized policies remain distinct from executed tests; negated or conflicting
genres remain contradictory. Scope, dates, metadata conflicts, local historical
quotations, unsupported syntax and extraction budgets still prevent eligibility.

When otherwise current matching sources contain claims but lack a genre, the
next action is **analyst source validation**, including review of unsupported
wording and bindings. It reuses retained quotations instead of asking for the
same document. The preview explains that unestablished dimensions do not imply
absent vendor documents. This action has no focused-request button and is
rejected by the service even with an insufficiency checkbox. The existing
separate manual analyst review remains available for an actual information gap.
No automatic source-type confirmation is introduced.

The draft generator version changes so older generated requests remain readable
history but cannot authorize current invitations without explicit re-review.
Bounded citations still prioritize adverse claims, including late claims in a
long original. Report/ZIP bytes and their source bindings remain exact.

TLS handshake/endpoint grammar, DR dependency-exclusion grammar and MFA specialist
evaluation are deferred. PAM-01 remains manual in this adapter. No authentication,
schema, storage, policy engine or authoritative risk logic is changed. All facts
require human confirmation; no control, risk or vendor approval is granted.

## Verification

The follow-on mixed-source review reproduced four failures on `fe3bbea`: TLS
and DR in both upload orders retained adverse citations but replaced exception
triage with generic source-kind review. A shared bounded message prefix now
puts an eligible, unconfirmed adverse candidate first on both next-action
surfaces. Source-kind validation remains an analyst-only action; it cannot
request vendor evidence. Ineligible adverse claims are not promoted, and
endpoint/exercise bindings and opposing accounts still require review.
Two further mixed-source boundary failures showed that untyped adverse quotes
could fill the citation cap and omit the leading eligible claim's quotation.
Eligible adverse citations now precede other adverse citations, retaining the
32-citation cap and all other relative ordering; full original quotes stay exact.
This does not change eligibility, grammar, stored records or generator version.
PR #68 compatibility remains a separate integration gate after owner-authorized
integration; its standalone CI and this PR's CI do not prove the combined tree.

Compile before pytest, using isolated synthetic SQLite/PostgreSQL and Chromium:

```bash
python -m py_compile app.py src/upload_evaluation.py src/focused_followup.py src/synthetic_analyst_workspace.py src/guided_assessment_package.py tests/test_m7_q2c1_source_compatibility.py tests/test_m7_q2c1_adverse_priority.py tests/test_m7_q2b_shadow_replay.py tests/fixtures/m7_q2b/run_shadow.py tests/test_focused_followup.py
DATABASE_URL=sqlite:///:memory: pytest -q tests/test_m7_q2c1_source_compatibility.py tests/test_m7_q2c1_adverse_priority.py tests/test_m7_q2b_shadow_replay.py tests/test_upload_evaluation.py tests/test_focused_followup.py tests/test_focused_state.py tests/test_focused_handoff.py tests/test_focused_upgrade.py
LMA_REQUIRE_BROWSER_TESTS=1 DATABASE_URL=sqlite:///:memory: pytest -q
# Repeat focused and complete suites against a disposable PostgreSQL 16 database.
# GITHUB_ACTIONS=true enables UUID-owned PostgreSQL fixture schemas locally.
git diff --check origin/main...HEAD
git diff origin/main...HEAD
```

Both GitHub Actions jobs compile before testing, replay both blind lanes and run
the complete suites, existing authenticated Chromium journeys and PostgreSQL
migration/schema checks. Fresh authored variations supplement the diagnostic
cases; neither set is independent human-adjudicated accuracy evidence. Leave the
PR draft and unmerged for independent review and explicit owner approval.

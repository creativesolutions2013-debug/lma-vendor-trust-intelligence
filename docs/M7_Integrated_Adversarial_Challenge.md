# M7 integrated evidence-to-question adversarial quality challenge

**Status: AI-assisted source review, not an independently executed second model/session.** Reviewed combined PR #68 + #69 code/test surfaces on the new integration branch, without changing synthetic gold, author fixtures, production assurance state, or source PR branches. The reviewer in this chat had access to PR descriptions and test assertions; this is **not blind** and cannot be advertised as independent AI validation or field accuracy.

## Challenge criteria and findings

| Challenge | Actual implementation/test evidence | Finding |
| --- | --- | --- |
| Customer threshold integrity | Q1 exercises a saved TLS 1.3 minimum and DR RTO 120-minute threshold, checks fingerprint/policy version; Q2 retains source-linked evaluation | **Covered synthetically**, not proof of correct extraction for arbitrary requirements |
| Source provenance/citations | Q1 asserts segment quote, document hash/fingerprint, location, unconfirmed flag; Q2 tests quote/filename/source binding and a full original in a 32-citation priority scenario | **Covered for authored examples**; quote existence does not prove the semantic reading |
| Adverse handling with untyped collateral | `src/focused_followup.py` prioritizes an eligible adverse fact in citation sorting; Q2 tests both uploaded orders and 32-citation cap | **Covered for leading eligible exception**; not proof that **all** adverse claims remain visible at cap |
| Source kind unknown | `source_kind_review_candidates` keeps locally eligible lexical claims distinct from technical proof; `draft_followup` uses `analyst_source_validation` instead of a vendor question for the tested case | **Covered for stated uncertainty**; qualification on locally conflicting date/service/source-context still requires conservative abstention |
| Already-supplied evidence | Source validation asks analyst to interpret **already supplied** claims; Q1 checks targeted TLS/DR dimensions and missing-evidence semantics | **Partially addressed**; author-designed tests do not quantify unnecessary real vendor requests |
| Demonstrated failure vs evidence gap | Q1 asserts Evidence Missing and no approved residual score with absent artifacts; Q2 checks no confirmed facts in preview | **Covered synthetically**; no automatic governed approval demonstrated |
| Production-authorization boundary | Source review tests assert read-only draft, no vendor approval or risk mutation; PR #69 modifies review/draft code only | **No observed mutation in reviewed code paths**; not a security proof for all endpoints |
| Regressions under simultaneous Q1 + Q2 changes | Combined integration head carries both suites and a reconciled workflow with separate compile/focused-test steps | **Pending exact-head hosted CI**; prior separate-green PRs do not establish integration correctness |

## Residual adversarial risks

1. **Citation truncation is deliberately bounded:** `_citations` stops at 32. Its sorting retains a leading eligible adverse quote before ineligible type-review claims, but does not prove complete coverage of every adverse fact if more than 32 distinct citations are supplied. Treat full evidence inventory as authoritative for review, not the capped draft.
2. **Evidence completeness is distinct from source type:** `draft_followup` checks incomplete extraction before source-kind review. Incomplete source excerpts may justify a fresh technical original, but this must not be translated into an assumed failed control or repeated vendor questionnaire.
3. **Questions are candidates, not avoided contacts:** Redundant-question minimization is supported by focused synthetic assertions, not measured analyst/vendor work or a statistically independent benchmark.
4. **Only narrow tested control families:** Q1 cases cover TLS/DR; no claim of generic domain rules, production document handling, or arbitrary MFA assurance.
5. **Isolation unavailable in this review:** The quality challenge was performed within the same assistant session used to coordinate integration, with known source/test context. A truly isolated blind AI run is not evidenced by this document.

## Acceptance / release gates

- Keep #68, #69 and this integration draft **unmerged**, leave main unchanged.
- Recheck latest exact integration head and CI: compile touched Python + app.py first; targeted Q1 and Q2 tests, full SQLite and PostgreSQL suites, authenticated synthetic browser journeys, PostgreSQL migrations/schema, and descriptive frozen M5C checks.
- Inspect the combined diff, including the CI workflow and any source byte/citation changes; use only synthetic data.
- If all pass, the integration is a **candidate for owner-reviewed synthetic development use**. It is **not independently adjudicated TPRM ground truth, production assurance or measured vendor effort reduction**.
- Defer production authorization, general-purpose control inference and dashboard additions.

**Reviewer decision before final CI:** no demonstrated critical defect in the reviewed focal code, but hold release until the combined exact-head gates pass. Do not label this analysis as a separately executed AI reviewer.

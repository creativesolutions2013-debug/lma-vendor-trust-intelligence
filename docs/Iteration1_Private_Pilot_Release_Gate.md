# Iteration 1 — Private synthetic end-to-end release gate

**Decision:** Iteration 1 is a private, synthetic, evidence-first **assessment pilot**. It is not a production tenant/vendor deployment, an autonomous AI assessor, or an authorized residual-risk approval system. Original roadmap (20 October 2026) is historical; implementation evidence here comes from inspected live main and PR #70 as of December 14, 2026.

## Combined candidate verification

PR #73 combines the assurance changes from #70 and the acceptance scenario from #72.
PR #74 adds guided progress. PR #75 scopes cookie value checks to the pilot.
Use the combined candidate for verification. The two original source branches
have overlapping workflow edits.

For the private walkthrough, use the exact loopback HTTPS origin printed by the
pilot and forward the same local port through SSH. A refused connection occurs
before the pilot receives a request. A rejected request is a separate result.
Do not relax Host, Origin, certificate, session or CSRF checks to troubleshoot.
Use separate synthetic analyst and vendor browser profiles.

Complete a provisional review before capturing the focused response. Verify
that the previous completion becomes stale and stays stale across a fresh
sign-in. After explicit completion, the export must carry a new snapshot
fingerprint with vendor approval, risk acceptance and technical confirmation
all false. The original review remains historical.

## Verified starting point

- Protected `main`: `ebaf8f3599b12e9fbd88ea4f8f21917a75469638` (merged PR #66, captured evidence and focused follow-up).
- Draft PR #70: `fe0b60ee48a0bc5ca6047c602f9d10807aa152b6` with PR #71 corrections integrated **into the feature branch**, not main. Exact-head Actions run `48907971408` passed Unit and PostgreSQL jobs.
- PR #71 independently reproduced five P2 source/interpretation/follow-up defects: additive DR timing; standalone illustrative/out-of-scope headings; distinct adverse/opposing citations displaced by 32-citation cap; parser-budget exhaustion becoming unnecessary vendor request; and different-date supporting DR readings misclassified as contradiction. An additional written additive-time case ("another hour") was reproduced and corrected. The linked challenge regressions and changed extractor/generator code are still pending PR #70 merge.
- Main's Phase 6–8 pilot is a **separate local loopback HTTPS** authenticated synthetic analyst/vendor experience, not the development Streamlit WebSocket UI. It reuses scoped custody, revisions and authorized review. No secure persistence may be added to Streamlit session state by assuming it is an authenticated principal.
- Existing `tests/test_focused_vendor_journey.py` has a real two-browser-profile Chromium run through save/upload, TLS and DR source evaluation, analyst action, focused vendor response, stale review, finish, fresh login and report ZIP. The focused acceptance gate introduced here reuses that infrastructure and asserts a release story in one deterministic test, including original-byte provenance and no automatic risk approval.

## Iteration 1 acceptance criteria (synthetic only)

| Stage | Smallest acceptance observation | Current status |
| --- | --- | --- |
| Intake and requirements | Assessed service/environment and captured customer policy thresholds visible | Existing separate Streamlit intake and HTTPS synthetic fixture; **not one unified provisionable buyer intake** |
| Vendor source | Bounded authenticated fixture representative supplies a scoped original; analyst explicitly captures it | Implemented in synthetic HTTPS pilot |
| Evidence interpretation | Source-quoted TLS 1.1 exception on alternate listener 9443, with unconfirmed meanings | Implemented in tested path, stronger PR #70 correction still draft |
| Evidence gap | DR exercise has supplied RTO/RPO but missing/excluded dependency coverage | Implemented in tested path; missing scope is **not** control failure |
| Question necessity | Proposed DR follow-up asks for missing coverage, not already supplied RTO/RPO; analyst explicitly confirms insufficiency | Implemented in synthetic pilot; **not measured vendor question reduction** |
| Response and reassessment | Targeted vendor response is captured, old request/review stales, prior originals preserved | Implemented in synthetic pilot |
| Finish and export | Analyst completes *provisional* review, relogs, downloads exact originals/source-linked report | Implemented in synthetic pilot; **not governed vendor approval** |
| Persisted risk decision | No AI/deterministic output activates governed residual risk or approves vendor | Guarded by assertions; a full authorized final risk sign-off is **not in this pilot** |
| CI | Compile before focused test; complete SQLite/PostgreSQL, browser journey and schema migrations | Check both jobs on the exact candidate commit |

Run `tests/test_iteration1_synthetic_acceptance.py` in both SQLite and disposable PostgreSQL. Existing `tests/test_focused_vendor_journey.py` supplies the full Chromium role separation test. No live API, internet, customer data, or real vendor invitation is permitted.

## Remaining product gaps and smallest proposed slices

**P0 / Release foundation — PR #70.** Recheck exact-head assurance source, tests and CI. Merge only with explicit owner authorization; the six corrected defects should not remain only in a draft if they are necessary for the publicized quality of the pilot. The combined candidate includes the corrections while the source PRs remain separate.

**P0 / One product-facing pilot path.** Reuse the authenticated HTTPS synthetic workspace as the single **pilot** entry point, not Streamlit's unauthenticated demo state. Add a concise guided start/progress/readiness panel *inside the existing authorized workspace*, if browser walkthrough shows that analysts cannot understand current steps. Do not build another app or duplicate assessment storage. A full requester-originated multi-tenant intake is a **later** slice, not evidenced here.

**P0 / Honest completion semantics.** The current pilot's **Finish review** means a completed source-linked **provisional** assessment; it does not confirm extracted technical meaning, create an authorized residual rating, approve the vendor, or initiate remediation. For a private synthetic demonstration, clearly label that fact and show pending exceptions/gaps in the report. A later governed decision integration needs its own authenticated role/authority + explicit confirmation and tests. Do **not** invent a fake approval toggle to complete the storyboard.

**P1 / Measured product value.** Keep a small scenario ledger: sources supplied; material source-cited concerns found/missed; supported vs unsupported conclusions; duplicate/necessary vendor questions; exact analyst actions; elapsed time only if observed. AI-only reviewer agreement is a development diagnostic, not independent field gold. Do not claim measured time or vendor-question savings from synthetic authored cases.

**Defer until real onboarding:** production IdP/vendor correspondence, durable delegated invitations, encrypted evidence/key custody, malware scanning, retention/backups, broader file formats, multi-tenant administration, extensive control/famework catalog, monitoring, ratings feeds and dashboards. Do not upload confidential vendor evidence into this private synthetic fixture.

## Suggested small feature-branch delivery sequence

1. **This branch:** one executable private E2E acceptance story and compile-before-test CI, with no runtime behavior changes.
2. **After PR #70 is owner-released:** prove the corrected adverse/citation/DR boundary behavior within the same browser acceptance test (or run a combined integration branch), without altering frozen benchmarks.
3. **Only if demonstrated UX friction remains:** one guided step indicator and explicit "provisional not approved" completion wording within the existing HTTPS workspace, with a bounded browser test.
4. **Separately authorized future work:** governed final decision integration and real secure vendor custody. Neither is required to mislabel Iteration 1 as a "private synthetic pilot".

## Verification and release recommendation

- Compile `app.py` and touched test Python **before** pytest.
- Run targeted acceptance, existing Chromium journey, complete SQLite and PostgreSQL suites, migration/schema verification, full GitHub Actions on exact head, then inspect complete diff.
- **Accept only a private development pilot** if these gates pass. Do not merge automatically, change main, or claim production risk approval.
- No evidence for quantitative field accuracy, question reduction, or analyst time savings exists from this new acceptance test; leave those metrics unmeasured.

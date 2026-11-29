# M7 Phase 9: source-bound analyst meaning review

Issue #67 follows the owner-approved merge of PR #66. Protected main
`ebaf8f3599b12e9fbd88ea4f8f21917a75469638` has the exact reviewed Phase 8 tree.
[Post-merge run 46308358960](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/actions/runs/46308358960)
passed both jobs before the coding branch was created: SQLite 3,255 passed /
228 expected skips; PostgreSQL 3,434 passed / 49 expected skips. Work uses
`feature/m7-analyst-meaning-review`. AGENTS, README, the official workflow,
Issue #65/latest handoff, Phase 8 and the M3D contracts were read; the other
16 draft PRs remain separate.

## Meaning review in the existing journey

The authenticated loopback HTTPS pilot adds individual **Confirm meaning**,
**Unsupported**, and **Ambiguous** decisions beside captured-source TLS/DR
candidates. Each candidate retains its full exact quotation, source location,
original SHA-256, proposed value and subject, customer threshold/version, scope,
date and uncertainty. Adverse interpretations are reviewed individually, with a
separate confirmation label. Every decision requires a rationale; confirmation
also requires an explicit acknowledgment of the full source context.

The existing M3D source-bound review contract validates the individual action.
The adapter also retains extraction and source-context blockers. A matching
quote or uploader declaration cannot erase a source-stated date/type/service
discrepancy. Qualified primary/alternate TLS endpoints retain their identity;
ambiguous postposed scope and multiple named exercises block confirmation.
These guards abstain from interpretation; they do not verify endpoint inventory
or exercise identity. Challenged candidates remain challengeable. The existing
contract requires a corrected source/context before confirming an interpretation
already challenged as unsupported or ambiguous.

Confirmation records the analyst's judgment of **what the source says**. It does
not authenticate the source, prove technical operation, satisfy an evidence need,
confirm complete scope, acknowledge the entire bundle or approve a control.
The existing threshold comparisons remain hypothetical candidate previews.
Whole-control outcomes stay Needs Review/Evidence Missing. Existing Accept and
Create Finding actions remain draft annotations; residual risk is unassessed and
the vendor decision remains pending.

## Durable history and currentness

Only the existing leased revision service can append native review history. It
reconstructs sources under fresh session, SQL and immutable-custody authority;
reviewer identity and time come from the server. Browser fingerprints compare
what was displayed and never authorize tenant, source, actor or outcome.

An explicit review creates a new strict version-3 state revision. Versions 1 and
2 remain readable without rewriting their historical meanings. Records preserve
the original candidate, historical policy/threshold/scope/uncertainty, decision,
rationale, actor/time, helper and context fingerprints and ordered record identity.
The existing 64 KiB state limit, four 64 KiB TXT originals and handoff-metadata
limits remain. There are at most 16 meaning-review records, each at most 8 KiB; oversized history is
rejected rather than truncated. No SQL table, migration, role or authentication
profile changes are introduced.

Relevant source, policy, date, candidate/helper meaning or analyst-decision changes
invalidate affected review, row annotations, focused requests and completion.
Unrelated requirement review remains current. Historical and superseded decisions
remain visible. The latest recorded requirement context gates active history;
older contexts do not regain authority after a newer context's review. Exact
source/policy/date context can be reused when no newer context judgment supersedes
it. External policy changes that were never saved remain undetectable.

A current unsupported/ambiguous interpretation produces a focused reconciliation
question with its exact disputed citation. It cannot supply dimensions used to
narrow an ordinary evidence request. The scoped vendor delivery/capture/append
and exact committed-response recovery guards remain in force.

## Synthetic walkthrough

Use the [Phase 8 private runtime and four-original walkthrough](M7_Phase8_Captured_Evidence_and_Focused_Followup.md).
Keep the service on loopback HTTPS with separately authenticated synthetic analyst
and vendor profiles. Use each fixture's actual observation date.

1. Capture the TLS scan and DR exercise through ordinary local invitations.
2. Inspect a TLS exception's full source and confirm its meaning with a rationale.
   Separately inspect and confirm one DR achieved-metric interpretation.
3. Challenge another individual interpretation as unsupported or ambiguous if
   appropriate. Inspect the resulting reconciliation question and cited original.
4. Explicitly confirm the remaining insufficiency, record one focused request,
   copy its question/code locally, submit the fixture response as vendor and
   explicitly capture it as analyst.
5. Inspect stale DR meaning/history beside unchanged current TLS review. A new
   source does not silently erase an older exclusion or resolve a draft finding.
6. Finish the synthetic review, export the cited report and exact originals,
   sign out, sign in again and verify resumed decisions and historical context.

## Verification and limits

Compile app.py and all changed Python modules before tests. Focused regressions
cover strict legacy/v3 state, exact source/context binding, separate adverse and
challenged meaning, requirement-specific currentness, forgery/replay/revocation,
concurrent revisions and actual cross-role Chromium report/resume. Full SQLite
and real PostgreSQL CI include existing migration/schema checks. The draft PR
records measured results and independent exact-head security/code review.

This remains a bounded synthetic TXT pilot with conservative English extraction.
No real vendor correspondence, confidential evidence, external AI, production
login/access, automatic finding closure, numerical risk reduction or governed
approval is enabled. Pending invitations/deliveries remain process-local; captured
originals and native review history persist. Append failure may leave an unattached
immutable original. Professional TPRM validation remains deferred until complete
end-to-end application delivery. Fixed synthetic tests do not establish real
accuracy, time savings or ROI.

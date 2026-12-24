# M7 Phase 8: captured evidence and focused follow-up

Issue #65 starts from protected main
`aa0005566d057f1d0f5f2a7871538fc2fa0afb1d`, after PR #64. Both jobs in
[post-merge run 46211790001](https://github.com/creativesolutions2013-debug/lma-vendor-trust-intelligence/actions/runs/46211790001)
succeeded before coding. Work uses `feature/m7-evidence-focused-followup`.
AGENTS, the official workflow, full issue/latest handoff, M3D/M5 and M7 Phase 5–7
contracts, current implementation and all 16 remaining open drafts were inspected.
M5/M6 AI/quality work and #21's alternate migration chain remain separate.

## What works in the browser

The existing loopback HTTPS pilot now shows source-cited TLS and DR comparisons
from captured, freshly authorized originals. Each row retains the customer's
saved threshold/version, service/environment, original hash, exact quotation and
location, technical dimension, provisional result and uncertainty. Source-stated
metadata remains separate from uploader declarations. Every candidate remains
unconfirmed. Existing typed evaluators perform the comparisons; no new policy
engine, language model or document-truth claim is introduced.

One proposed follow-up is derived from the remaining dimension of a requirement.
The analyst reviews the original, supplies a separate rationale and explicitly
confirms insufficiency before **Request focused evidence** records the question.
**Create focused local invitation** binds the existing synthetic vendor handoff
to that exact current request. Copy its question and one-use code locally to the
separately authenticated fixture vendor. The vendor retains upload-only access;
there is no new evidence/report/analyst-note read capability and no message is
sent. Explicit analyst capture appends the response and re-evaluates the affected
requirement. The report, original-byte ZIP and resumed assessment retain both
request history and response provenance.

Question selection is deliberately conservative:

- TLS separates endpoint and source-kind evidence. It identifies a cited
  below-policy listener or missing configuration/operating tests; statements for
  listener 443 cannot establish an alternate endpoint or a complete inventory.
  Exact quoted primary/alternate and environment qualifiers remain distinct even
  when ports match. Ambiguous endpoint bindings require clarification before
  combining record types or calling protocol statements contradictory. Postposed
  on/in scope qualifications retain an endpoint-binding gap rather than being
  silently collapsed into a port identity.
- DR keeps completion and achieved objectives on the same original. Policy
  targets never become achieved metrics. When current candidates already supply
  completion/RTO/RPO, the proposed question addresses remaining service/dependency
  coverage or a cited exclusion instead of asking for those metrics again.
- Context discrepancies, conflicts and incomplete extraction prevent unsafe
  narrowing. Stale, out-of-service or ineligible material cannot supply current
  technical proof. Retained older policy material does not erase a usable current
  technical record or its uncertainty.

This is one proposed question per tested requirement, followed by an explicit
human necessity decision. It is not a verified answer, passing control or an
automatic request to every vendor. Other applicable families remain in the
existing manual review lifecycle without new specialist drafting rules.

## Bounded state and authorization

No database table, frozen migration, role constraint or authentication profile is
changed. Version 1 assessment packets and handoff metadata remain readable and
are never rewritten. An explicit focused request creates a new assessment-state
version 2 revision with a strict bounded follow-up history. Each record binds the
exact question, generator version, requirement, post-review row/draft fingerprints,
action timestamp and action-history ordinal. The generated question remains
distinct from the analyst's reason. Legacy annotations cannot silently become
sendable requests. A newer action or re-request invalidates the older request,
including when the trusted timestamp is identical.
Generator version 3 also leaves version 1/2 draft records inert until a fresh,
explicit request; stored historical questions are never rewritten by a rule fix.
An outdated latest focused question also makes prior completion stale and is
withheld from live request lists. The analyst must record a fresh request or
replacement review before finishing. Its original wording remains in history;
withheld questions are disclosed, not counted as resolved evidence gaps.

Handoff metadata version 2 retains the exact request snapshot with the captured
response, separately from the vendor identity and analyst custody actor. Existing
immutable byte/hash/ownership guards remain unchanged. The saved-state limit is
64 KiB, handoff metadata 4 KiB, and inventory four distinct UTF-8 TXT originals of
at most 64 KiB each. Oversized state or provenance denies; nothing is truncated.

The focused question preview shows at most 32 quotations. A saved analyst
action retains every cited segment across the relevant originals, up to 128
citations per action and the same 64 KiB limit for the entire revision.
Long quotations or earlier reviews can exhaust that byte budget sooner.
Older pilot builds reject actions with more than 32 citations. Use the updated
reader when resuming a runtime containing those actions.

Invitation creation, delivery, capture and append reconstruct current request
bindings under fresh session/SQL/custody authorization. Browser fingerprints are
comparison inputs, not tenant or evidence authority. Request identity includes
the relevant source bundle, customer threshold/version and analyst action;
unrelated requirement reviews can remain current. Changed relevant evidence,
context, date, policy, helper meaning or analyst action invalidates a request.
Append uses the existing optimistic revision check. Revocation/capture and
reentrant lease callbacks retain PR #64's serialization and exact-record checks.

Own-response recovery requires the exact committed custody ID, generation, hash,
invitation and immutable request snapshot. It does not grant a general stale-
request bypass. An unconfirmed custody acknowledgment remains terminal; a
confirmed receipt can retry only append. A failed append may leave an unattached
immutable original. Pending invitations/deliveries are process-local and lost on
restart; recorded questions, captured originals and appended provenance persist.

## Run the complete synthetic journey

Use the private, development-only Phase 7 runtime and independently chosen fixture
passwords; never expose or forward it publicly:

```bash
env -u DATABASE_URL AUTH_MODE=development python -m src.synthetic_analyst_pilot \
  --directory /tmp/lma-focused-followup --port 8443 --vendor-submissions
```

1. Sign in as analyst and save [the recovery plan](../fixtures/synthetic_focused_followup/dr-plan.txt)
   for BCP-01, kind `policy`, with its stated observation date.
2. Create an ordinary local invitation for ENC-01. In a separate vendor browser
   profile, sign in and submit [the TLS scan](../fixtures/synthetic_focused_followup/tls-scan.txt),
   kind `test`. Return as analyst and capture it. Inspect the cited TLS 1.1
   listener against the saved minimum TLS 1.2 threshold.
3. Create an ordinary BCP-01 invitation and submit/capture
   [the exercise](../fixtures/synthetic_focused_followup/dr-exercise.txt), kind `test`.
   Inspect the unconfirmed achieved metrics and excluded identity provider.
4. Record a draft TLS finding if appropriate. For BCP-01, inspect the proposed
   narrow question, enter your reason and confirm the remaining gap. Create a
   focused local invitation and copy its exact question/code to the fixture vendor.
5. Submit [the response](../fixtures/synthetic_focused_followup/dr-response.txt), kind
   `test`, through that invitation. Explicitly capture and reassess it. The old
   BCP-01 request/review and completion become stale; unchanged TLS review stays
   current. Earlier claims and exclusions remain visible. New claims do not
   silently supersede old evidence or establish full coverage.
6. Review the changed sources, finish the synthetic review, sign out/sign in,
   resume and download the package. Check exact originals/hashes, policy version,
   request question/analyst rationale, currentness and response-to-request link.

Use each fixture's stated observation date; capture time never substitutes for
observation time. Inspect the date against the current captured policy before
using a fixture. These four originals fill the inventory intentionally.

## Verification and limits

Focused tests measure whether fixed synthetic source shapes yield one scoped
question and avoid re-asking supplied dimensions. A completed DR record with
achieved objectives and a dependency exclusion yields one coverage question;
already cited per-endpoint TLS protocol evidence narrows the missing inventory/
remaining-record question. These are authored question/content counts, not real
accuracy, questions-avoided, human time savings or ROI measurements.

Compile `app.py` and touched modules before tests. Run focused plus complete
SQLite and real PostgreSQL CI, state/metadata v1 compatibility and strict v2
validation, scope/staleness/authorization/replay/callback/commit regressions and
an actual two-profile Chromium journey. Review the full diff and obtain an
independent exact-head code/security review. Keep the PR draft and unmerged.

Production remains disabled. There is no confidential evidence, real vendor
correspondence, external AI, production IdP, malware quarantine, encrypted file
service, durable delegation, retention/backup system, semantic fact confirmation,
automatic finding resolution, authoritative residual-risk rating or vendor
approval. Unsupported wording and complete service scope require human review.
The saved methodology is a captured snapshot; external unsaved policy changes
remain undetectable. Professional TPRM validation stays deferred until complete
end-to-end application delivery, per the owner instruction.

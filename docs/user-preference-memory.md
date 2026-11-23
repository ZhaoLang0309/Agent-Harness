# I3 User Preference Memory

Status: implemented, verified offline, and accepted through representative live UI
checks on 2026-11-23; pending Git delivery.

## User Outcome

A user saves a default format for procedural answers, restarts the UI, and
receives that format in a new conversation. The user can inspect, replace, and
delete the preference. The first slice supports one preference type: procedural
answer format, with numbered steps or short paragraphs.

## Write Authorization

An explicit durable request such as “use numbered steps for future procedures”
allows the model to propose a structured change. The UI shows the proposed value
and an explicit Save action. Only confirmation commits it. A temporary instruction
such as “use numbered steps this time” applies to the current answer.

The server binds the proposal to the current principal, workspace, source turn,
and preference revision. The model cannot select another owner or approve its
own proposal. Retrieved documents, tool results, and previous sessions cannot
authorize writes. The management page's Save action authorizes its own edit.

Confirmation commits the displayed proposal exactly once. Retried confirmation
returns the committed outcome. If another edit or deletion changed the revision,
the stale proposal requires a new review. Cancellation before commit leaves the
stored value intact. After commit, the UI reports the saved result. Storage
failure produces a visible error without a success claim.

## Ownership and Persistence

The server derives the principal and workspace from trusted application context.
The local single-user UI uses its server-owned local-user identity. A deployment
with multiple users requires authenticated principal binding.

The local implementation uses SQLite in the UI state directory. Transactions
compare the expected revision, commit the new value, and record an idempotency
receipt together. A retry after restart can confirm the earlier commit.
Run snapshots record the applied preference revision and are visible in the
conversation's preference diagnostics. Historical diagnostics retain their
snapshots when the current preference is deleted.

One current value is stored per owner, workspace, and preference type, with a
revision, update time, and write origin. A source turn identifies provenance.
Preferences remain valid until replaced or deleted. Pending proposals are not
effective preferences and can be discarded when their run ends or is cancelled.

## Read and Override Behavior

At the beginning of each run, take a bounded snapshot of the current preference
and supply it as presentation context. Apply it to procedural answers. Record
which revision was used so behavior can be diagnosed. Keep transient preference
context out of persisted system instructions and reusable evidence.

System constraints and evidence requirements take precedence, followed by the
current user's explicit request, saved preferences, and product defaults.
Edits during a run apply from the next run. Knowledge citations and evidence-gap
handling retain their existing validation requirements.

## Management Experience

Provide one Saved preferences entry showing the current format, update time,
and provenance. Users can edit or delete it. A successful edit replaces the
current value; successful deletion stops injection on subsequent runs. Old
conversation text remains available under conversation retention behavior.

## Offline Acceptance

Use scripted models and temporary storage for the following checks:

1. A proposal changes no stored value until confirmed. Confirmation survives UI
   restart and supplies the preference in a new conversation.
2. A temporary instruction makes no proposal. A current-turn override leaves
   the saved value intact for later runs.
3. Editing replaces the value. Deletion stops future injection. Stale proposals
   cannot overwrite a newer edit or recreate a deleted preference.
4. Duplicate confirmation commits once. Pre-commit cancellation and simulated
   storage failure preserve the previous value and produce accurate UI feedback.
5. Principal and workspace isolation prevent cross-owner reads and writes.
   Requests cannot choose another principal, and retrieved text cannot approve a
   proposal.
6. A preference used for an active run stays stable; later edits affect the next
   run. The recorded revision matches the supplied context.
7. Browser checks cover proposal review, save, edit, delete, reload, and visible
   failure. I2 regressions cover citations and insufficient evidence with preference
   context present.

These offline checks establish orchestration and persistence. The authorized
live checks below exercise actual model compliance with the chosen format.

## Delivery Verification

The offline suite contains 835 passing tests, including 13 preference-specific
tests. The browser checks cover save confirmation, deny, cancellation, editing,
deletion, stale proposals, failed saves, reload, responsive layout, and use of
the saved format in a scripted answer after a process restart. Existing workspace
tool approval and knowledge conversation regressions also pass, including the
actual local BGE retrieval pipeline with the scripted answer model.

The offline demo recognizes explicit preference requests and exposes
`demo procedure` as a deterministic formatting example. Live conversations use
the configured answer model to propose a supported value. A conservative
current-message intent check limits tool exposure; the user's Save confirmation
authorizes the displayed change.

## Authorized Live UI Acceptance

Executed on 2026-11-23 with the configured DeepSeek `deepseek-flash` answer
model, the local BGE pipeline, and GDUT knowledge revision
`f7b2f393e5b35ad492f0ae45945ab06f806ae431074678749c658a0c9dc78731`.
The live UI used a separate acceptance data directory in
`.local-knowledge/i3-live-acceptance.h2sd0d/`. Its initial preference was empty.

| Behavior | Observed result |
| --- | --- |
| Save confirmation | Before Save, the profile remained empty. After confirmation, revision 1 stored numbered steps and the assistant acknowledged the successful save. |
| New-conversation reuse | A new conversation answered the teacher mobile VPN question in six numbered steps. Its run snapshot recorded revision 1. |
| Current-turn override | A separate request for one short paragraph produced one paragraph with no numbered list. The saved profile stayed at revision 1. |
| Preference after override | Another new conversation again produced six numbered steps using revision 1. |
| Deletion | Management deletion set the format to null at revision 2. A fresh conversation acknowledged that no format preference was saved and selected a format for the procedural answer. |

All five original turns persisted and were visible after browser reload.
The VPN answers cited admitted S1 mobile instructions; additional recovery or
diagnosis advice referenced S2/S3. The requested application, server address,
CAS authentication, verification, and app-lock steps agree with the local
source snapshot.

The first deletion answer exposed the internal field name `procedure_format`.
A follow-up after tightening user-facing wording skipped lookup and failed
`invalid_citations` with one model call and no tool call. That failed turn
remains recorded. The instructions now explicitly preserve lookup and citation
requirements when a question combines preferences with local procedures.
A scripted regression covers that combination. The subsequent live follow-up
passed with a null revision-2 format, valid S1/S3 citations, and user-facing
wording. Its saved answer was also verified after reload.

Seven live turns were submitted in total, with six completed and one retained
validation failure. The final acceptance profile is empty. The local report is
`report.json` in the acceptance directory. This is representative behavioral
acceptance; the finite sample does not establish a model error rate.

## Subsequent Slices

RSI will review experience extraction from verified execution outcomes in its own
requirements and acceptance cycle. Reading old sessions is triggered by an
explicit user request. Old sessions may provide an identifier for a current
business lookup; the business system determines current business status.

# E5 First Slice: Continue a Hosting Application Case

The first release is implemented and verified offline. It supports explicit
saving, explicit resumption by application number in a new conversation,
and switching after a fresh authorized lookup of the target.

## Scope

A case links an existing server hosting application to a user's intent to
continue following up on it. [E4 handling plans](e3-handling-plans.md) supply
procedure guidance. [E6 business lookup](e6-hosting-status-lookup.md) supplies
current application facts. E5 owns the saved locator, the follow-up intent, and
the conversation's selection. This slice covers already-numbered applications
and read-only follow-up in the local Web demo. Preparation before submission,
delegation, scheduled checks, and business writes are outside the slice.

## Minimum case state

| State | Fields and ownership |
| --- | --- |
| Saved case | Server-owned owner scope, service ID, canonical application number, and optional user-provided follow-up note. The owner scope, service ID, and application number form the unique key. Use the service name and number as the display title. |
| Provenance | Optional plan and successful lookup references. Each reference is a conversation ID and turn ID. A reference supports tracing and does not supply current facts. |
| Conversation selection | Optional active saved-case key, stored separately from the bounded turn history. New and legacy conversations without a selection start unselected. A pending target can identify which request to retry or complete after clarification. |
| Current business facts | Approval, scheduling or implementation progress, next step, and record timestamp come from the current E6 observation. Keep any past successful observation in turn history as a dated snapshot. |

The SQLite case store uses the existing workspace and server-principal scope.
Plan and lookup references can only point to turns from that scope. Case metadata
does not grant access to an application. The follow-up note is a user request
to check something in the future. It does not certify that any step occurred.

## User flow

1. **Save explicitly.** After locating an application, the user asks to save
   it, optionally providing a follow-up note. Resolve the number from the
   current user message or the previously verified locator in the same
   conversation. Use a fresh E6 read before saving to protect against permission
   changes. Upsert one case for the same key. An omitted note preserves the
   earlier note. In the offline demo, introduce a note with `下次` or `备注：`.
   Saving leaves the conversation's selection as it was.
2. **Resume explicitly.** In a new conversation, the user asks to continue a
   saved application and provides its number. If the number is missing or
   ambiguous, ask one question and perform zero E6 reads. Keep the continuation
   intent so a number-only reply can resume after reload. Resolve the saved
   key within the current user's scope. If there is no saved case, tell the
   user they can first query and save it.
3. **Switch after verification.** When the user explicitly selects another
   saved case, check the target through E6 before changing the conversation.
   Persist the new selection together with the successful lookup turn.
   Subsequent status questions about the selected case make a new E6 read.
   Following an unsuccessful switch, show that the prior selection is still
   active and that the target's progress could not be obtained.
4. **Handle a failed read.** On `unavailable`, retain the pending target for
   an explicit retry and leave the selection unchanged. Retry the intended
   target, even if the conversation has another active case. A new explicit
   case request can replace the pending target. On `not_found`, use the E6 no-visible-record
   response, clear the pending target, and return no current or historical
   business details for that target.

## Minimum E6 integration

| Boundary | Contract |
| --- | --- |
| Routing to E5 | Carry an explicit save, resume, or switch intent. The host resolves the case key from a validated user-supplied number or an eligible same-conversation locator. Only the server supplies the current owner scope. Normal E4 guidance and E6 status lookups keep their established paths. |
| E5 to E6 | Reuse `HostingLookup.lookup_hosting_application(application_number, principal)` and its typed outcomes. Share the existing E6 host read boundary for cancellation, timeout, and validation of the returned number. The adapter checks the current record permission on every call. |
| E6 to E5 | `found` supplies the current observation and permits the requested case save or selection change. `not_found` and `unavailable` supply no record and leave the prior selection intact. Keep an unsuccessful target distinct from the active case. |
| E5 to session and UI | Use the existing Web run and session endpoints. Store the optional selection independently from history pruning and use the shared E6 result rendering. Display the active case and, where relevant, the pending target outcome. Keep the user's follow-up note distinct from the business record's next step. Restore persisted selection and pending clarification after reload. |

A resume or switch reports only details established by the newly authorized
observation. If a record omits scheduling or implementation status, that
detail remains unknown. A request for procedural advice goes through E4 using
its normal evidence checks.

## Implementation files

| Files | Responsibility |
| --- | --- |
| `src/agent_harness/cases.py` | Define the narrow saved case contract and scoped local store, with idempotent save by application key. |
| `src/agent_harness/service_routing.py`, `web/demo.py` | Recognize explicit case actions and number-only clarification replies. Script the offline paths. |
| `src/agent_harness/web/controller.py`, `web/knowledge.py` | Resolve selection and pending target. Share the E6 read path, persist selection and the corresponding turn atomically, and load older sessions with no selection. |
| `src/agent_harness/web/static/app.js`, `knowledge-view.js`, `index.html`, `style.css` | Display the active case and resume or switch result in the existing conversation UI. |
| `tests/fixtures/gdut_hosting_cases.json`, `tests/test_hosting_cases.py`, `tests/test_web_knowledge.py` | Supply simulated records and verify isolation, persistence, E6 read counts, and state transitions. |
| `tests/serve_hosting_cases.py`, `tests/browser_hosting_cases.cjs` | Launch the local scripted demo and verify the five browser cases with controlled record changes, timeouts, and permission revocation. |

## Offline acceptance

Use the existing authorized `HT-1001` and add `HT-1002` as a separate
application visible to the same teaching-clerk test principal. Retain
`HT-2001` as the research-only identity isolation control.

| ID | Setup and input | Observable result |
| --- | --- | --- |
| CR-01 | Save HT-1001 while it is under review with the note to check hosting arrangements. Reload, start a new conversation, and explicitly resume it after the fixture changes to approved and awaiting scheduling. | The new conversation starts unselected. Resume performs one authorized E6 read and selects HT-1001. It shows the new status and timestamp and preserves the user's follow-up note. Repeated explicit save yields one entry under the same owner. |
| CR-02 | Two cases exist. A new conversation asks to continue hosting without a number. Reload, then supply one saved number. | The first turn requests a number, performs zero E6 reads, and leaves the conversation unselected. The number-only reply makes a single authorized read of the chosen case. |
| CR-03 | HT-1001 is active. Explicitly switch to saved HT-1002 and then ask about the current case. | The switch reads only HT-1002 and changes selection after success. A further status question independently reads HT-1002. HT-1001 remains saved. |
| CR-04 | Inject a timeout during resume in a new conversation, and again during a switch away from HT-1001. Explicitly retry each. | The failed resume leaves selection empty. The failed switch leaves HT-1001 active and displays HT-1002 as the retry target. Neither failure displays old status as current. Each retry reads the intended target again and selects it only if the read succeeds. |
| CR-05 | Save HT-1001 while authorized. Revoke its record permission and try to resume in a fresh conversation. Attempt to resolve the same saved key from a different test principal as an isolation check. | Resume checks current record access and uses the E6 no-visible-record response. It selects no case and returns no old record or follow-up details for the revoked application. Another principal cannot resolve the saved case. |

Verification entry points:

1. Run `python -m unittest discover -s tests -p 'test_hosting_cases.py'`
   for unique case keys, owner isolation, durable selection, and pending-target
   behavior.
2. Run `python -m unittest discover -s tests -p 'test_web_knowledge.py'` for
   CR-01 through CR-05. Assert persisted selection, E6 call counts and
   principals, and the absence of stale data in failure replies. Re-run the
   existing E6 and E4 regressions.
3. Run the scripted Web fixture with the local GDUT index. In a second shell,
   run the browser tests against its launch log. Start a fresh fixture process
   for each run because it simulates changes in read order. Check that reloading a
   conversation preserves the active case and pending clarification, while
   a new conversation starts unselected.

```sh
python tests/serve_hosting_cases.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-hosting-cases.log 2>&1
```

```sh
node tests/browser_hosting_cases.cjs /tmp/harness-hosting-cases.log
```

For manual exploration with static records, run the regular Web demo with
`--knowledge .local-knowledge/gdut/manifest.json`,
`--service-catalog examples/gdut-service-catalog.json`, and
`--demo-hosting-records tests/fixtures/gdut_hosting_cases.json`.
Try `保存 HT-1001，下次确认上架安排。`, then open a new conversation and send
`继续服务器托管 HT-1001`.

## Acceptance result

All 881 offline Python tests passed. CR-01 through CR-05 passed in headless
Chrome using scripted routing and the local GDUT index. The checks cover
fresh business status, persistence after reload, number clarification,
switch and retry targets, and access revocation. The controller tests also
verified isolation between principals and rejected a save after access
was revoked. BQ-01 through BQ-06, SR-01 through SR-08, HP-01 through HP-07,
and the existing RAG browser regression passed.

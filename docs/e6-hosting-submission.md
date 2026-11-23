# E6 Authorized Write Slice: Submit a Hosting Application Draft

The first authorized write slice is implemented and verified offline. It
submits preloaded hosting drafts, reconciles ambiguous writes through receipts,
and requires authoritative proof of non-acceptance before a new confirmation
and retry under the original submission ID.

## Scope

Submit one selected preloaded draft to the local simulated service hall.
The draft contains the applying unit, intended use, responsible person and
administrator contacts, device parameters, and environmental needs. Draft
authoring, editing, withdrawal, reminders, and unattended retries are outside
this slice. Draft changes in tests come from the simulated business system.

Acceptance means the service hall created an application that can be read
through the [E6 status lookup](e6-hosting-status-lookup.md). Approval and
hosting arrangement remain downstream business facts. The first release
uses only the offline demo and synthetic identities. E5 can follow the new
application after the user explicitly saves it.

## Minimum integration contract

| Operation | Inputs | Results and authority |
| --- | --- | --- |
| `prepare_hosting_submission` | Draft ID and server-owned principal | Returns an authorized preview, denied, or incomplete. The host reports unavailable when preflight fails. The simulator checks submission authority for the applying unit. Read access alone provides no submission authority. |
| `submit_hosting_draft` | Draft ID, confirmed revision, stable submission ID, attempt number, and server-owned principal | The simulator rechecks submission authority and draft revision inside the write boundary. It returns an authoritative receipt when available. Successful creation and its receipt share one business transaction. |
| `lookup_submission_receipt` | Stable submission ID and server-owned principal | Checks receipt access and returns the latest authoritative attempt and its outcome. The read has no business side effects. Only an authorized accepted receipt includes the application number. |

The host resolves the draft ID from an explicit user selection. The model
may route the request. The browser displays the server-built preview, and
only the authenticated confirmation action dispatches the write. The
confirmation endpoint, `POST /api/sessions/{session_id}/hosting-confirmation`,
takes a confirmation ID and allow or cancel decision. The host supplies the actor, frozen revision, submission ID and
attempt from durable state. Use the existing session and run endpoints for
preview, history, and explicit receipt checks. Pattern the UI on existing
tool approval, with a durable business confirmation record that can outlive
an active run.

An accepted receipt carries the submission ID, attempt, draft ID and
revision, application number, and receipt time. An authoritative
`not_accepted` receipt identifies the matching attempt and the reason it
closed with no application created. A processing result, absent receipt,
timeout, unavailable service, or malformed response leaves the write
outcome unknown. An unauthorized read exposes no application or draft
details. Only a receipt matching the stored operation and current attempt
can resolve an outstanding write.

## Confirmation and durable state

- Store confirmations and submission operations in the server-owned local
  state. A confirmation records its ID, actor and workspace scope, owning
  conversation, draft ID, exact revision and preview payload, submission ID,
  and expiry. The local demo uses a five-minute expiry. Confirmation consumption is atomic. Cancel, expiry, or a
  changed revision invalidates the preview. A page reload in the same
  conversation can show a still-valid pending confirmation.
- Keep the submission record independent of the conversation transcript.
  Persist the stable submission ID, draft binding, current attempt, and
  dispatch state before calling the business adapter. Keep the last verified
  receipt or mark the result as awaiting reconciliation. A restart with a
  dispatch in progress restores it as awaiting reconciliation. A new
  conversation can explicitly look up the recorded submission ID after
  ownership and current receipt access are checked.
- Cancellation before dispatch closes the pending confirmation. A browser
  disconnect or a stop after dispatch leaves the result awaiting
  reconciliation until the business system provides an authoritative
  receipt. Show the stable submission ID so the user can request that check.
- The simulator enforces one accepted application per draft and a unique
  binding between draft and submission ID. Repeated or concurrent
  confirmations do not open a second attempt. An already accepted submission
  returns its original receipt to an authorized caller. An in-flight or
  unresolved attempt blocks a second dispatch for the draft.
- Only an authoritative receipt that closes the current attempt as
  `not_accepted` can reopen the operation after an ambiguous result.
  The simulator must prevent a late completion of that closed attempt.
  Run a fresh preflight and require a new confirmation. The next attempt
  advances its attempt number and uses the original submission ID. An
  old receipt cannot unlock a newer unresolved attempt.
- The host records confirmation, dispatch and reconciliation events with
  their IDs and outcomes. Keep draft contact details in the protected
  preview and away from routine trace messages. The simulator owns the
  application and receipt. The local record owns the confirmation and
  recovery state.

The host and the simulated service hall use separate local SQLite databases.
A successful business transaction stores the submitted draft snapshot, a
new application in the simulator's HT-3xxx range, and the accepted receipt.
The fixture can drop a response after the business transaction commits or
close an attempt before any application is created. These scenarios preserve
the uncertainty at the adapter boundary.

## Implementation files

| Files | Responsibility |
| --- | --- |
| `src/agent_harness/hosting_submission.py` | Define the draft, confirmation, receipt and submission state contracts. Implement the local store, simulator operations, and uniqueness and closed-attempt rules. |
| `src/agent_harness/business_lookup.py` | Supplies the existing lookup contract implemented by the simulator, which can delegate reads for preloaded status records to the original reader. |
| `src/agent_harness/service_routing.py`, `web/demo.py`, `web/__main__.py` | Route explicit preview and receipt requests and enable the simulator in the offline demo. |
| `src/agent_harness/web/controller.py`, `web/app.py` | Orchestrate preview, scoped confirmation, dispatch and receipt reconciliation. Add a narrow confirmation action and reuse the existing routing turn format. |
| `src/agent_harness/web/static/app.js`, `knowledge-view.js`, `index.html`, `style.css` | Display draft preview, confirm and cancel controls, and verified or unresolved outcomes. |
| `tests/fixtures/gdut_hosting_submissions.json`, `tests/test_hosting_submission.py`, `tests/test_web_knowledge.py` | Supply synthetic drafts, authority and faults. Verify adapter, persistence and Web integration. |
| `tests/serve_hosting_submissions.py`, `tests/browser_hosting_submissions.cjs` | Launch offline browser fixtures and check preview, confirmation, reload and reconciliation. |

## Offline acceptance

Use a complete draft owned by the teaching unit, an incomplete draft and a
research-unit draft outside the teaching clerk's submission authorization.
Include a readable application or draft for which that principal lacks
submission authority.

| ID | Setup and input | Observable result |
| --- | --- | --- |
| WS-01 | Authorized teaching clerk previews and explicitly confirms the complete draft. | Zero dispatches before confirmation. One application and one accepted receipt after confirmation. The normal E6 status reader can retrieve the returned number under the authorized identity. |
| WS-02 | Try an incomplete draft, a submission by a reader without write permission, and cancellation of a valid preview. | Each branch produces an actionable message and zero business writes. The UI cannot confirm a cancelled preview. |
| WS-03 | Revoke submit authority or bump the draft revision after preview. Also exercise an expired confirmation. | Each original confirmation fails to create an application. A new authorized preview and confirmation are required. |
| WS-04 | Send duplicate confirmation requests, including overlapping requests for the same draft. | At most one attempt is dispatched and one application is created. Successful duplicates resolve to the same application number. |
| WS-05 | Commit application and receipt, then lose the response. Reopen the UI and explicitly check the receipt. | The local operation initially shows awaiting reconciliation. The receipt check returns the original application number. The application and dispatch counts remain one. |
| WS-06 | Lose the response before accepting. Return an absent or processing receipt first. Later close the attempt as not accepted. | While unknown, duplicate confirmation or re-preview cannot dispatch. After the matching terminal receipt, show a new preview and require fresh confirmation. The retry uses the same submission ID and a new attempt number. An older receipt cannot resolve it and the closed attempt cannot create a late application. At most one application exists. |

Verification entry points:

1. Run `python -m unittest discover -s tests -p 'test_hosting_submission.py'`
   for confirmation binding, authoritative reconciliation, duplicate
   dispatch and late-attempt protection.
2. Run `python -m unittest discover -s tests -p 'test_web_knowledge.py'` for
   WS-01 through WS-06 through the host. Assert business write counts,
   stable IDs, saved recovery state, and authorized receipt visibility.
3. Run the fixture server and Playwright driver below against local records
   and the scripted model. Re-run the E6 query and E5 continuation browser
   suites as regressions.

```sh
python tests/serve_hosting_submissions.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-hosting-submissions.log 2>&1
```

```sh
node tests/browser_hosting_submissions.cjs /tmp/harness-hosting-submissions.log
```

For manual use with static data, run the regular Web demo with
`--knowledge .local-knowledge/gdut/manifest.json`,
`--service-catalog examples/gdut-service-catalog.json`, and
`--demo-hosting-drafts tests/fixtures/gdut_hosting_submissions.json`.
Send `提交草稿 HD-0001` to open the preview. Use the confirmation button
to submit. For an unresolved operation, use **Check receipt** or send
`查询提交回执` followed by the submission ID.

## Acceptance result

All 885 offline Python tests passed. WS-01 through WS-06 passed in headless
Chrome. A direct inspection of the browser fixture's business database
confirmed one application each for normal submission with duplicate
confirmations, response loss after commit, and retry after explicit closure.
The integration tests also checked stale receipts and late attempts, and
verified that a different principal could not read the receipt. The E4 routing
and plan, E5 continuation, E6 read-only lookup, and RAG browser regressions
passed with the scripted model and local GDUT index.

## Combined hosting workflow

The combined offline demo enables the draft and handoff fixtures on the same
workspace. The simulator saves the application, receipt, and shared
follow-up record in one SQLite transaction. The submitting employee starts as
the current follow-up owner. Read, send, and receive grants come from the
workflow draft fixture. A failed enrollment rolls back the application and
receipt. E6 reads, E5 continuation, and E5 handoff use the same shared record.

Start the local employees with the combined fixture. Keep the same data
directory across employee processes, and use a fresh directory for each run.

```sh
python tests/serve_hosting_handoffs.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --demo-hosting-drafts tests/fixtures/gdut_hosting_workflow_drafts.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-hosting-workflow.log 2>&1
```

```sh
node tests/browser_hosting_workflow.cjs /tmp/harness-hosting-workflow.log
```

The browser passed service routing, cited planning, explicit draft selection,
confirmed submission, query, save, resume, handoff, and the recipient's query
and continuation in a new conversation. It used the number returned by
the receipt throughout. Direct SQLite inspection confirmed one application,
one receipt and one transfer for that number. All 891 offline Python tests and
the standalone E4, E5, E6, and RAG browser regressions passed.

### Post-commit response loss

Repeat the combined workflow with a fresh data directory. Add
`--lose-submit-response` to the fixture server command and `--recover` to
the browser command. The fixture-only fault calls the real simulator and
drops the response after the accepted transaction commits.

The browser verifies that the submitting employee sees an unresolved result
with the same submission ID after reload. Requesting the same draft preview
again keeps that result unresolved and presents no second confirmation.
The receipt check returns the original application number on attempt one.
Both employees then use that number for status, continuation and handoff.
Chrome passed the fault scenario and a clean normal run. A direct SQLite
check found exactly one dispatch, one accepted receipt, one application,
and one responsibility transfer in each run, all tied to the same
submission and application. All 891 offline Python tests passed.

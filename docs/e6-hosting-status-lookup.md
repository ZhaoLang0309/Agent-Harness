# E6 First Slice: Read-Only Hosting Application Status

The first release is implemented and verified offline. It resolves an
application by exact number, can reuse a previously resolved number within
the same conversation, and performs a fresh authorized read for each status
request.

## Scope and authority

The assistant answers current-status questions about one server hosting
application. The local simulator stands in for the service hall and owns
application facts. The [E4 plan](e3-handling-plans.md) and its sources describe
the procedure. The policy identifies the network center as responsible for
arranging hosting after approval. The application record establishes
whether this request was approved and whether hosting was arranged.

The slice covers reads only. Submission, withdrawal, reminders, searches by
unit or equipment, and cross-conversation recall are outside its scope.
Enable the read adapter explicitly in the offline Web demo. The existing
unsupported-status response remains available when the adapter is absent.

## Lookup flow

1. Route actual hosting status requests to the business lookup. Published
   policy questions stay on the RAG path. Apply the existing service
   selection and priority clarification before dispatch.
2. Validate the number in the current user message. Demo numbers use the
   whole identifier `HT-` followed by four ASCII digits, with ASCII letter
   case normalized for exact matching. A single explicit valid number takes
   precedence over session context. An invalid number or multiple distinct
   numbers require clarification before reading. Save the pending lookup
   intent so a number-only follow-up can resume the request after reload.
3. For a clear reference to the same matter, reuse the last successfully
   resolved number in the current conversation. Ask for a number if the
   reference is ambiguous. A new matter, an unresolved switch or a lookup
   miss clears the active locator. A temporary failure on the same matter
   can retain its locator for a retry.
4. Read once per eligible turn using the server-owned test identity. The
   adapter checks its current access scope on each read. An application
   number, a unit name in the prompt, and earlier successful reads confer
   no access.
5. Render from the typed outcome. Show the simulated source, record status,
   record update time, and any separately reported next step. If the record
   omits a detail, leave it unknown. Save the observation as historical turn
   data. Reuse only the locator for a subsequent status query.

## Minimum integration contract

| Boundary | Contract |
| --- | --- |
| Router to host | A distinct hosting status intent enters the read path only for a matched service with the capability enabled. The host takes the application number from the user message or validated same-matter context. Model-generated queries provide neither number nor identity. |
| Host to read adapter | One internal operation, `lookup_hosting_application(application_number, principal)`, receives the canonical number and server-owned principal. The adapter checks current record access before returning any details. The prompt and request body cannot override the principal. |
| Read outcomes | `found` carries the number, status, timezone-aware record update time, optional next step, and simulated source label. `not_found` covers both an absent and an inaccessible record. `unavailable` covers timeout, adapter failure, or an invalid result. Misses and failures carry no record fields. |
| Host to session and UI | Save an optional typed lookup turn through the existing Web run and session endpoints. Store successful observations as historical snapshots and render the latest query's own outcome. Clarification uses the existing flow. The host formats the response without a second model call. A failed read exposes no raw adapter error. |

## Simulated records

The test data grants visibility by explicit test principal. The requesting unit
and the principal are independent fields.

| Application | Requesting unit | Visible to | Initial status | Record updated at | Next step |
| --- | --- | --- | --- | --- | --- |
| HT-1001 | Demo Teaching Unit | demo-teaching-clerk | Approved | 2026-11-20 10:30 +08:00 | Awaiting scheduling by the network center |
| HT-2001 | Demo Research Unit | demo-research-clerk | Under review | 2026-11-20 11:15 +08:00 | Not provided |

The fixture harness can replace records or change fault behavior between reads.
For BQ-05, start HT-1001 under review at 09:00 +08:00 on the same date, then
replace it with the approved snapshot above. For BQ-04, inject a timeout
after a successful read. For the additional BQ-06 revocation check, revoke
visibility after a successful read and reuse its locator. The assistant
exposes no mutation operation.

To try the demo with static records, run the following from the repository
root and open the printed loopback URL. The demo uses the server-selected
`demo-teaching-clerk` principal and keeps its conversation data scoped to
that principal. Ask whether `HT-1001` was approved.

```sh
python -m agent_harness.web --demo \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --demo-hosting-records tests/fixtures/gdut_hosting_status.json \
  --data-dir "$(mktemp -d)"
```

## Implementation files

| Files | Responsibility |
| --- | --- |
| `src/agent_harness/business_lookup.py` | Define the read contract and number validation. Implement the local simulator and per-read access check. |
| `src/agent_harness/service_routing.py` | Recognize hosting status intent independently from published policy questions and unsupported operations. |
| `src/agent_harness/web/controller.py`, `web/knowledge.py` | Resolve same-matter locators, dispatch with the trusted principal, and save typed outcomes. |
| `src/agent_harness/web/__main__.py`, `web/demo.py`, `web/static/knowledge-view.js` | Wire the opt-in simulator and scripted route. Render lookup outcomes in conversation history. |
| `tests/fixtures/gdut_hosting_status.json`, `tests/test_business_lookup.py`, `tests/test_web_knowledge.py` | Hold synthetic records and check the lookup contract and Web integration. |
| `tests/serve_business_lookup.py`, `tests/browser_business_lookup.cjs` | Start the offline browser fixture with controlled updates and faults, and verify the visible outcomes. |

## Offline acceptance

| ID | Setup and input | Observable result |
| --- | --- | --- |
| BQ-01 | Teaching clerk asks whether HT-1001 was approved. | One authorized exact read. Displays approved and awaiting scheduling, the application number, simulated source, and record update time. |
| BQ-02 | New conversation asks about hosting approval without a number. Reload and then supply only HT-1001. | First turn asks for the number with zero business reads. Follow-up makes one authorized read. A new conversation cannot reuse a prior number. |
| BQ-03 | Teaching clerk asks for HT-9999. | One read returns no visible match. The user is asked to check the number. Submission and approval remain unknown. |
| BQ-04 | Successful HT-1001 read, then a timeout on a same-matter status request. | The follow-up performs a new read and reports that current progress could not be verified. A retry can reuse the locator. The current turn has neither a record observation nor a no-match result. |
| BQ-05 | HT-1001 changes from under review to approved between reads. The user asks about the same matter. | The follow-up reuses only the number and returns the new status and update time. The earlier observation remains historical. |
| BQ-06 | Teaching clerk requests HT-2001. Also revoke access to HT-1001 after a successful read and ask about the same matter. | Each read uses current access. The current reply matches BQ-03 and contains no record fields. |

Verification entry points:

1. Run `python -m unittest discover -s tests -p 'test_business_lookup.py'`
   for identifier validation, exact matching, per-read access, and outcome
   mapping.
2. Run `python -m unittest discover -s tests -p 'test_web_knowledge.py'` for
   BQ-01 through BQ-06. Assert read counts, principal, and saved turn data.
   Verify that a policy question still uses RAG and that an explicit new
   number replaces a previously resolved number.
3. Start the offline browser fixture and capture its launch log. Run the
   Playwright browser acceptance in a second shell. Start a fresh fixture
   process for each run because the fixture scripts changes in read order.
   Also run the existing
   service routing regression with the adapter disabled and the E4
   handling-plan browser cases.

```sh
python tests/serve_business_lookup.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-business-lookup.log 2>&1
```

```sh
node tests/browser_business_lookup.cjs /tmp/harness-business-lookup.log
```

## Acceptance result

All 877 offline Python tests passed. BQ-01 through BQ-06 passed in headless
Chrome with the scripted model and the local GDUT index. The browser
verified number-only continuation after reload, timeout after a successful
read, a refreshed status and timestamp, and the same no-match response
after access was revoked. SR-01 through SR-08 with the adapter disabled,
HP-01 through HP-07, and the existing RAG browser regression also passed.
The results cover synthetic records and a server-selected test principal.

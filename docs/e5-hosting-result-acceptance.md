# E5 Hosting Result Acceptance: Read-Only Verification

The first read-only slice is implemented and verified offline. The assistant
checks the latest simulated business acceptance result, explains return
reasons and recorded correction requirements, and can check again after correction.

## Scope and authority

When an employee asks whether a hosting application is complete, use the
application number and current authority to look up its acceptance. The
reference simulation uses confirmation of installation in the assigned rack
position as its acceptance criterion. The [E4 plan](e3-handling-plans.md)
describes the published procedure. Only the simulated business system
supplies an acceptance decision. The slice does not create decisions, update
business records, submit corrections, or change follow-up responsibility.

## Minimum integration contract

Use a dedicated read operation, `lookup_hosting_acceptance(application_number,
principal)`. The host supplies the principal and canonical number. The
adapter reads application status, current implementation revision and its
latest acceptance decision in one authorized snapshot. The revision
identifies a version of the actual implementation record. It is independent
of the hosting draft version, submission attempt, knowledge revision, and
E5 responsibility revision.

| Field or result | Meaning |
| --- | --- |
| Application and implementation | Return the canonical application number and current application status on authorized reads. Return the implementation revision when one exists. No implementation record is a valid waiting state. |
| Acceptance decision | Optional record with decision ID, application number, implementation revision, outcome (`passed` or `returned`), evidence or return reason, and a timezone-aware recording time. Include a correction instruction only if supplied by the source. |
| `found` | Authorized snapshot. It may lack a decision. Check its application number and compare the decision's application and revision with the authorized current record. |
| `not_found` | No visible match. Use the existing E6 message for absent and inaccessible records. Return no acceptance details. |
| `unavailable` | Timeout, unavailable authority, or malformed business response. Report that completion could not be verified. |

### Result rules

- **Completed.** The current decision is `passed`, belongs to the requested
  application and its current implementation revision, and includes its
  verification basis and recording time. The business snapshot also reports approval.
- **Returned.** A matching `returned` decision means the application remains
  unfinished. Display the authorized reason and any recorded correction
  instruction. When the source omits that instruction, say it was not given.
- **Pending.** A current authorized snapshot without an acceptance decision
  shows the known application status and that acceptance is pending. If there
  is no implementation record, explain that acceptance cannot start yet.
- **Cannot verify.** An older decision cannot certify the current revision.
  A wrong-application decision, invalid or incomplete decision, or failed read
  also cannot certify completion. Do not copy the old result into the new turn.

## Continuation and presentation

Use an explicit application number or a clearly referenced selected
[E5 case](e5-hosting-case-continuation.md). Within the same conversation,
the existing E6 locator rules can also resolve a verified application.
Ask for a number when there is no unique target. No business read occurs
before clarification. Each acceptance check performs a fresh authorized
read, including after reload, handoff or correction. General questions about
the acceptance procedure continue through the knowledge route.

Render a typed observation in the existing Web conversation. Store it as
dated history when allowed. The current reply takes its facts from the new
read, and the selected case stays intact on return, unavailability or denial.
A successful read reports the authoritative acceptance state without closing
a different case or changing the company's application state.

## Implementation files

| Order | Files | Responsibility |
| --- | --- | --- |
| 1 | `src/agent_harness/hosting_acceptance.py`, `src/agent_harness/hosting_handoff.py` | Define the version-bound observation and result rules. Read the reference fixture and current grants consistently from the shared simulator. |
| 2 | `src/agent_harness/service_routing.py`, `web/demo.py` | Route explicit completion checks using the existing shared hosting simulator in offline mode. |
| 3 | `src/agent_harness/web/controller.py`, `web/knowledge.py`, `web/static/knowledge-view.js` | Resolve the target, reuse host cancellation and identity boundaries, and save and render the result. |
| 4 | `tests/fixtures/gdut_hosting_acceptance.json`, `tests/test_hosting_acceptance.py`, `tests/test_web_knowledge.py`, `tests/serve_hosting_acceptance.py`, `tests/browser_hosting_acceptance.cjs` | Run deterministic fixtures, controller tests and Chrome acceptance. |

## Offline acceptance

| ID | Setup | Observable result |
| --- | --- | --- |
| AC-01 | An approved application has no current acceptance decision. Ask if it is complete. | A fresh read reports approval and pending acceptance. The application stays unfinished. |
| AC-02 | The current implementation revision has a valid passed decision. Check an explicitly selected case. | A fresh read reports completion with the correct application number, criterion, and recorded time. |
| AC-03 | The current decision is returned because installation confirmation is missing. Later the simulator replaces it with a valid passing decision for the corrected implementation revision. | The first read displays the return reason and recorded correction requirement. A subsequent read of the same application reports completion only after the new decision is present. |
| AC-04 | A passed decision exists for an earlier revision, while the application points to a new revision. | Current completion cannot be verified. The old decision supplies neither current completion nor a correction requirement. |
| AC-05 | After a successful read, inject a timeout and separately revoke current access. | Timeout leaves the case selected and reports that progress could not be verified. Revocation returns no acceptance details and follows the E6 no-visible-match behavior. The current reply does not reuse the earlier result. |

Verification entry points:

1. Run `python -m unittest discover -s tests -p 'test_hosting_acceptance.py'`
   for snapshot validation and outcome rules.
2. Run `python -m unittest discover -s tests -p 'test_web_knowledge.py'` for
   AC-01 through AC-05, exact read counts, scoped visibility and saved turns.
3. Launch `tests/serve_hosting_acceptance.py` with the local GDUT manifest
   and reference catalog and capture its launch log. Run
   `node tests/browser_hosting_acceptance.cjs <launch-log>`. Verify normal
   completion, return and correction, stale decision, unavailability and
   permission revocation. Re-run combined hosting workflow acceptance.

```sh
python tests/serve_hosting_acceptance.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-hosting-acceptance.log 2>&1
```

```sh
node tests/browser_hosting_acceptance.cjs /tmp/harness-hosting-acceptance.log
```

The browser fixture updates the corrected record between reads and injects
outage and revocation in sequence. Use a fresh fixture process for each run.

## Acceptance result

All 893 offline Python tests passed. AC-01 through AC-05 passed in headless
Chrome. The checks covered number clarification after reload, continuation
by the selected case, correction with a new version and result, stale records,
timeouts, and revoked access. Both combined workflow browser scenarios passed,
including response loss after commit, with one dispatch, application, receipt,
and transfer in each run.

### Combined workflow through completion

Use the [combined hosting workflow](e6-hosting-submission.md#combined-hosting-workflow)
commands with a fresh data directory for each scenario. Add `--verify-result`
to both the fixture server and browser commands. To exercise post-commit response
loss, also add `--lose-submit-response` to the server and `--recover` to the browser.

After the recipient accepts the handoff and resumes the same application in
a new conversation, the browser checks pending acceptance, a returned decision
that names the missing installation confirmation, and a pass for the corrected
implementation. The offline fixture supplies those business updates in order.
The browser reloads after the returned decision and verifies that the later
pass uses a newer record time and the same application number.

Both normal and response-loss workflows passed in Chrome. SQLite inspection
found one dispatch, one application, one accepted receipt, and one transfer
in each run. The recipient remained the responsible employee, and the final
acceptance matched that application and implementation revision two. All
893 offline Python tests passed.

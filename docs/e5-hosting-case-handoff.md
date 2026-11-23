# E5 Handoff Slice: Transfer Hosting Follow-up Responsibility

The first handoff slice is implemented and verified offline. It selects one
recipient by employee ID and transfers responsibility after the designated
recipient explicitly accepts and a fresh authorization check passes.

## Scope and information ownership

Transfer follow-up responsibility for one existing server hosting application
inside the offline demo. The current responsible employee sends one invitation
to one identified recipient. The [E6 status lookup](e6-hosting-status-lookup.md)
remains the source of current application progress. The application owner,
business approvals, and record access continue to follow the business system.

The simulator stores a shared follow-up record keyed by workspace, service and
application number, with a current responsible employee and revision. The
fixture seeds its initial responsible employee. The
[E5 personal case store](e5-hosting-case-continuation.md) remains user-scoped.
Saving a personal case
confers no shared responsibility. After accepting, the recipient can query
the application as themselves and explicitly save a personal case.

The invitation contains the application number, service, sender and recipient
employee IDs, a short sender-reviewed follow-up note, and decision metadata.
The sender must explicitly approve the preview. Keep the sender's chat
history, personal case notes, source excerpts, materials and contacts in
their existing scopes. The invitation carries no previous business status.
The recipient can request current status using their existing access rights.

## State and effects

| State | Entry or decision | Effect on responsibility |
| --- | --- | --- |
| Preview | Resolve exactly one employee ID in the simulated directory. Verify that the sender is the current responsible employee with handoff authority and that the recipient can view and take responsibility for the application. Show the matched employee and the exact note. | Unchanged. The recipient has no invitation yet. |
| Pending | The sender confirms the preview. Repeat the authority and shared record revision checks before persisting the invitation. Allow one pending invitation per application. | The sender remains responsible. |
| Accepted | The designated recipient explicitly accepts. Recheck sender authority, recipient authority and current record access, current responsible employee, and shared record revision. | Save the accepted decision, new responsible employee and transfer record in one transaction. |
| Declined | The designated recipient explicitly declines. An optional short reason is visible to the sender. | The sender remains responsible. A declined invitation cannot be accepted. |

A failed authorization check or temporarily unavailable authority produces
no transfer. If the recipient loses eligibility while an invitation is
pending, leave the invitation unresolved and hide its details from the
recipient until current record access and receive permission permit viewing.
The recipient can decline an invitation
addressed to them without retrieving application details. Repeated requests
for the same final decision return the stored outcome to an entitled
participant. Conflicting terminal decisions cannot change it. There is no
automatic transfer, redirection, or expansion of access.

## Minimum integration contract

| Boundary | Operation |
| --- | --- |
| Assistant to host | Prepare a handoff for a canonical application number, exactly one employee ID and an explicitly supplied follow-up note. Resolve identifiers from the user request or an explicitly selected case. An ambiguous or missing recipient requires clarification before preview. |
| Host to coordinator | `prepare_handoff(application_number, recipient_employee_id, note, principal, session_id=...)` returns a validated preview bound to the sender, recipient, note, conversation and shared responsibility revision. `confirm_handoff(preview_id, principal, session_id=...)` revalidates and sends the invitation. Repeated confirmations return the existing state. The host supplies the identity from the authenticated runtime. |
| Participant to coordinator | `list_handoffs(principal)` returns that employee's visible incoming and outgoing invitations. `decide_handoff(handoff_id, decision, principal, reason)` accepts or declines only for the designated recipient. Return a typed decision or denied, unavailable or conflict outcome. An unrelated identity cannot distinguish a missing invitation from one addressed to others. |
| Coordinator to authority | Use a single simulated authority for employee identity and application grants. Check current read, send and receive permissions as applicable. The simulator should validate the grants and shared responsibility revision inside the same transaction that accepts an invitation. E6 status reads use the same seeded record visibility. |
| Coordinator to Web | The existing run opens a preview. The browser confirms through `POST /api/sessions/{session_id}/handoff-confirmation`, reads the inbox and outbox through `GET /api/hosting-handoffs`, and responds through `POST /api/hosting-handoffs/{handoff_id}/decision`. UI commands carry only IDs and decision data. Case ownership, grants and user identity come from server state. |

Shared responsibility and invitation decisions persist independently of chat
history. The audit record preserves the application, prior and new responsible
employee, decision and time. Acceptance compares the expected responsible
employee and revision in the transaction,
so simultaneous or stale replies cannot record a second transfer.

For offline browser acceptance, use separate authenticated browser contexts
and server-bound demo identities for the sender, recipient and unrelated
employee. Their local private sessions stay partitioned. The contexts share
only the simulated business records, grants and handoff state. No browser
request parameter can select its acting identity.

## Implementation files

| Files | Responsibility |
| --- | --- |
| `src/agent_harness/hosting_handoff.py` | Define the invitation, decision and follow-up responsibility contracts. Implement the simulated authority, role checks and atomic decision storage. |
| `src/agent_harness/service_routing.py`, `web/demo.py`, `web/__main__.py` | Route explicit handoff requests, script offline routing and bind demo employee identities on the server. |
| `src/agent_harness/web/controller.py`, `web/app.py` | Resolve and confirm previews, expose participant-scoped inbox views, and apply recipient decisions. Reuse the E6 lookup for current progress under each employee's identity. |
| `src/agent_harness/web/static/index.html`, `app.js`, `knowledge-view.js`, `style.css` | Render the sender preview, invitation list, recipient decision controls and outcome. |
| `tests/fixtures/gdut_hosting_handoffs.json`, `tests/test_hosting_handoff.py`, `tests/test_web_knowledge.py` | Provide synthetic employees, shared responsibility and grants, and verify the contract and authenticated Web flows. |
| `tests/serve_hosting_handoffs.py`, `tests/browser_hosting_handoffs.cjs` | Launch isolated identities against shared simulator state and exercise HO-01 through HO-03 in Chrome. |

## Offline acceptance

Use `HT-1001` with current responsible employee `E-101` and intended
recipient `E-102`. Use `E-103` as an unrelated identity. Add independent
fixture scenarios with the send grant missing, the receive grant missing,
and access revoked after sending.

| ID | Setup | Observable result |
| --- | --- | --- |
| HO-01 | E-101 selects E-102 by exact employee ID, confirms the note and sends. E-102 accepts, then repeats the decision. | The sender remains responsible while pending. One accepted decision and one transfer make E-102 responsible. The recipient sees only the permitted note and can query E6 as themselves. |
| HO-02 | E-102 declines a pending invitation and optionally gives a reason. | The sender sees the decline. Responsibility stays with E-101. A subsequent accept cannot change the decision. |
| HO-03 | Separately try a sender without handoff authority, a recipient without receive authority, acceptance after revocation, and access or acceptance by E-103. | The first two branches create no invitation. Revocation prevents acceptance and suppresses invitation details outside current access. E-103 sees no details and cannot decide. Responsibility remains with E-101. |

Verification entry points:

1. Run `python -m unittest discover -s tests -p 'test_hosting_handoff.py'`
   for exact recipient resolution, permission checks and atomic decisions.
2. Run `python -m unittest discover -s tests -p 'test_web_knowledge.py'` for
   HO-01 through HO-03 using distinct authenticated principals. Verify both
   the visible payloads and the persisted responsible employee.
3. Start the multi-identity offline fixture and run the browser driver against
   its launch log. Use the base port and the next two loopback ports for the
   three labeled, independently authenticated demo URLs. Verify the sender
   preview, recipient inbox, outcome after reload and the third identity's
   denied view. Re-run E5 continuation and E6
   business lookup and submission regressions.

```sh
python tests/serve_hosting_handoffs.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-hosting-handoffs.log 2>&1
```

```sh
node tests/browser_hosting_handoffs.cjs /tmp/harness-hosting-handoffs.log
```

For manual use, start one `python -m agent_harness.web --demo` process per
employee on a distinct loopback port and give them the same workspace and
data directory. Set `--knowledge` and `--service-catalog` as above, pass
`--demo-hosting-handoffs tests/fixtures/gdut_hosting_handoffs.json`, and bind
each process with `--demo-employee E-101` or `--demo-employee E-102`. The
handoff fixture supplies the E6 records for this demo. As E-101 send
`交接 HT-1001 给 E-102，备注：确认上架安排`, review the preview, and send the
invitation. Open **Hosting handoffs** in E-102's browser to decide.

## Acceptance result

All 890 offline Python tests passed. HO-01 through HO-03 passed in headless
Chrome across three separately authenticated browser contexts. Direct
inspection of the browser fixture database found one responsibility
transfer, one declined invitation, and one pending invitation with its
recipient view redacted. The E4 routing and plan, E5 continuation, E6
read-only lookup and authorized submission, and RAG browser regressions
also passed using scripted models and the local GDUT index.

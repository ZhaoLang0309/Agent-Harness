# E6 Second Service: VPN Incident Lookup and Continuation

The offline VPN incident slice is implemented. It exercises the same
read-only lookup and case continuation path as server hosting. The VPN
FAQ describes how to report an incident to the network center. Incident
numbers, processing states and access grants in this demo are synthetic.
The VPN capability reads existing incidents. Hosting retains its separate
submission, handoff and completion operations.

## Shared path

- The service catalog declares the reference prefix and field label for
  each read-capable service. The composition root enables only the readers
  with a configured adapter. The host resolves IDs from user text and scoped
  session context before dispatch.
- Each service adapter receives the canonical number and server-owned
  principal. It returns a structured record, an unavailable result, or a
  no-visible-match result. VPN incidents retain their own labels, including
  processing and awaiting user feedback. The Web controller uses the same
  dispatch and session logic for both services.
- Saved cases and active or pending selections pair the service ID with the
  reference number. Existing hosting rows and saved conversations load
  through their original database keys and default hosting service.
  A malformed or mismatched explicit number cannot fall back to an earlier
  selection. A failed switch preserves the active case and binds an explicit
  retry to the attempted target.
- Current VPN progress uses a new authorized read. Procedural questions
  still use the existing VPN knowledge route and its admitted evidence rules.
  The offline fixture supplies status changes and timeouts in read order.

## Offline verification

Run the targeted or full Python suite with the local environment.

```sh
python -m unittest discover -s tests -p 'test_service_reads.py'
python -m unittest discover -s tests -p 'test_web_knowledge.py'
```

Start the offline fixture against a fresh data directory.

```sh
python tests/serve_vpn_migration.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-vpn-migration.log 2>&1
```

Run the browser driver in a separate shell.

```sh
node tests/browser_vpn_migration.cjs /tmp/harness-vpn-migration.log
```

The browser passed number clarification after reload, fresh VPN state after
resumption, switching between the two services, rejection of a mismatched
number, retry of the original target after a cross-service switch timeout,
and the shared no-visible-match response for unauthorized and absent VPN
incidents. The unit and Web tests also checked per-service case keys and
that VPN writes are unsupported. All 897 offline Python tests passed. The
existing hosting browser slices and the combined workflow through completion
passed with both normal submission and response loss after commit.

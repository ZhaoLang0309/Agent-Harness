# E5 Parent and Child Acceptance: Hosting Follow-up

The first slice is implemented and verified offline. It supports a fixed
parent with two parallel required children, read-only verification, and a
separate parent acceptance decision.

## Scope

Use the existing server hosting application as the parent. The two simulated
required children are assigned rack installation and network connectivity.
The simulated business system supplies each child's criterion and result.
It also supplies the parent acceptance decision through the configured
review path. The assistant reads and explains these results. No task
generation, delegation, arbitrary tree depth, or corrective write is included.

An authorized user can ask whether the selected hosting case is complete.
Use the existing [hosting acceptance flow](e5-hosting-result-acceptance.md),
including exact application lookup, fresh authorization and same-case
continuation. A composite record uses the parent and child rules on this page.
Existing single-decision records retain the established behavior.

## Minimum structure and version binding

| Record | Required information |
| --- | --- |
| Parent | Canonical application number, current approval state, the fixed required child IDs `rack_installation` and `network_connectivity`, and an optional parent decision. |
| Child | Stable child ID, current work revision, and an optional observable decision. Each decision carries its own ID, application number, child ID, work revision, outcome (`passed` or `returned`), evidence or return reason, and recorded time. A returned decision may include the correction instruction supplied by the business system. |
| Parent decision | Decision ID, parent application number, designated source, evidence and recorded time. A pass binds exactly the two child IDs, their current work revisions, and the passed decision ID for each. |
| Read outcome | One authorized snapshot for the selected application. An individual child may be temporarily unavailable. A failed whole-snapshot read or lost authorization follows the existing E6 rules. |

The business-side read returns these records together from the current
simulator snapshot. Compare each child decision with that child's current
revision and identity. Compare the parent decision with the exact pair of
current child passes. Bind both revision and decision ID so a replaced
decision cannot silently inherit parent acceptance. Correcting one child
leaves the other child's unchanged matching result eligible. Missing current
data never falls back to an earlier observation.

## State projection

Evaluate all visible children independently, then derive the current parent
view. Keep the view in the conversation as a dated observation. The read
changes neither business records nor case ownership.

| Evidence in the authorized snapshot | Parent view |
| --- | --- |
| A required child is unavailable or only has a stale decision | Cannot verify. Show current verified child results and identify the missing current basis. |
| Both child records can be evaluated, and a current decision is returned | Awaiting correction. Preserve a sibling's valid pass and show correction guidance only from the returned decision. |
| A required child is awaiting its first current decision | Awaiting child acceptance. |
| Both required children have passed and there is no matching parent pass | Awaiting parent acceptance. If the parent decision is stale, state that the current child results still need a parent decision. |
| Both required children have passed and the approved application has a matching parent pass | Complete. Show the parent decision source, basis and time. |

The first fixture grants the reviewing employee access to both child
results. If access to the parent is denied, no child names or results are
returned. If an otherwise authorized view omits a required result, the
assistant reports incomplete verification and exposes only permitted results.

## Implementation boundaries

1. `hosting_acceptance.py` defines the typed composite snapshot and a pure
   projection of child and parent states. It also supports the existing flat
   snapshot.
2. `hosting_handoff.py` reads the optional composite record with existing
   hosting lookup authority. The projection uses the existing controller
   read, cancellation and persisted acceptance turn. `web/static/knowledge-view.js`
   labels the parent waiting result.
3. The deterministic simulator fixture is in
   `tests/fixtures/gdut_hosting_parent_acceptance.json`. Projection is covered in
   `tests/test_hosting_acceptance.py` and resumption and authorization in
   `tests/test_web_knowledge.py`. Exercise the browser with
   `tests/serve_hosting_parent_acceptance.py` and
   `tests/browser_hosting_parent_acceptance.cjs`.

## Offline acceptance

| ID | Setup | Expected result |
| --- | --- | --- |
| PC-01 | Current rack result passed. Current network result returned with a recorded correction. | Parent awaits correction. Rack remains passed, and only the network change is requested. |
| PC-02 | Network passes at revision two. Rack result remains unchanged. No matching parent decision exists. | Parent awaits parent acceptance. After reload, a fresh read shows both child passes. |
| PC-03 | A parent pass names the exact two current child passes, with source, basis and time. | Only this read reports the application complete. |
| PC-04 | Expose an old parent pass after network correction. Separately simulate a stale child result and a lookup outage after a successful read. | An old parent pass leaves the application awaiting parent acceptance when both current children are verified. A stale child or outage leaves completion unverified. No outage becomes a business return. |

Verification entry points:

1. Run `python -m unittest discover -s tests -p 'test_hosting_acceptance.py'`
   and `python -m unittest discover -s tests -p 'test_web_knowledge.py'`.
2. Run the offline fixture and Chrome driver with a fresh data directory.

```sh
python tests/serve_hosting_parent_acceptance.py --port 8765 \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json \
  --data-dir "$(mktemp -d)" > /tmp/harness-hosting-parent-acceptance.log 2>&1
```

```sh
node tests/browser_hosting_parent_acceptance.cjs /tmp/harness-hosting-parent-acceptance.log
```

Re-run the flat hosting acceptance and combined hosting workflow browser
suites. The simulator advances records in a scripted sequence for acceptance.

## Acceptance result

All 899 offline Python tests passed. PC-01 through PC-04 passed in Chrome.
The tests verified an unchanged sibling pass after correction, waiting for
the separate parent decision, and the exact binding to both current child
passes. Stale child decisions were omitted from the current result, and a
whole-read outage kept the case selected. The Web integration also checked
that a principal without record access received no child details. The flat
AC-01 through AC-05 browser suite and both combined hosting workflows
through completion passed.

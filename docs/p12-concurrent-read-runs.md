# P12 First Slice: Concurrent Read-Only Runs

The first slice runs two simultaneous read-only business queries in a
single local process. Each employee can start one active run, and the host
rejects additional work immediately when both slots are occupied.

## Workload and ownership

Employee A reads an authorized server hosting application. Employee B reads
an authorized VPN incident. A third demo identity is used to probe capacity
and retries. All controllers run in one process with a shared slot limiter.
Each controller retains its current principal-scoped sessions, run records,
and cancellation signals. The business adapters apply current authorization
to each read.

The composition root binds an independently generated local bearer token to
each preconfigured demo principal. The common origin serves static assets.
The host selects the controller for each API request from the authenticated
token before consulting any session or run ID. A request cannot supply its
own principal. This reuses loopback mode and separate browser contexts for
the demo. Production authentication and browser-pushed event streams are
outside the slice.

The concurrent demo admits business status reads and their clarifications.
Submission, handoff, case mutations and management writes are unavailable in
this mode. Existing local conversation records can still store observations.
The regular single-user launcher retains its existing behavior.

## Admission and cancellation

| Boundary | Implemented behavior |
| --- | --- |
| Admit at the host | Check session ownership and per-principal busy state before claiming a slot. Claim synchronously in the owning event loop before starting the run or performing run setup. The same employee's overlapping start uses the existing busy response. Full global capacity returns HTTP 429 with an explicit retry message. There is no waiting queue and no run record for a rejected start. |
| Own a slot | A shared process-local limiter returns a lease for the admitted run. The controller owns the lease until run teardown. If setup or task creation fails, release the lease before returning the error. Use one release path per acquired lease. |
| Read and cancel | Use the authenticated controller's existing session polling and cancellation endpoints. An unknown or foreign session or run ID cannot expose metadata or cancel work. The runtime cancels and joins only the selected run's owned tasks. |
| Release after cleanup | A stop request signals cancellation. The slot remains occupied while adapter cleanup, event finalization or terminal persistence is in progress. Release after teardown settles and record the terminal state. A later explicit retry may acquire the released slot. |
| Browser disconnect and shutdown | A browser poll or navigation ending does not stop an already admitted read. Explicit stop cancels the run. During process shutdown, stop admitting, signal owned controllers and await cleanup before leaving the process. |

Share immutable read dependencies where suitable. Mutable run events,
cancellation flags, preferences and saved conversation state retain their
current owner boundaries. Establish the first timing baseline with an async
scripted adapter that pauses at controlled points. Concurrent model serving,
CPU-heavy retrieval, database contention, and production capacity require
separate measurements.

## Offline acceptance

| ID | Setup | Observable result |
| --- | --- | --- |
| CC-01 | Hold A's hosting read after dispatch. Start B's VPN read before releasing A. | B settles while A is still waiting. Both histories and event lists identify their own run and service. Cross-principal reads and cancellations are rejected. |
| CC-02 | Keep B active. Cancel A and hold A's cancellation cleanup. Ask C to start during and after cleanup. | During cleanup, C still receives 429. After cleanup, C can start; B runs to completion. A's terminal state is cancelled and its subsequent query can also run. |
| CC-03 | Hold two admitted reads and send a third request and a same-employee overlapping request. Also simulate setup failure after a slot is taken. | The overloaded request returns 429 immediately, the same employee receives the existing busy response, and neither starts adapter work. Setup failure leaves no slot occupied. |
| CC-04 | Compare one serial run and one overlapping run with the same scripted slow and fast reads. Record monotonic timestamps at start, fast completion, stop and cleanup completion. | The completion order proves the fast call bypasses the slow wait. Report serial and concurrent elapsed time and cancellation-to-cleanup time as local observations. Use controlled gates for pass conditions and a test watchdog for hangs. |

## Files and entry points

1. `src/agent_harness/web/admission.py` owns the process-wide lease.
   `web/controller.py` checks per-principal limits, associates the lease with
   the run and releases it after teardown.
2. `src/agent_harness/web/app.py` and `web/concurrent_demo.py` compose the
   local authenticated controllers and expose the read-only route set.
   `web/static/app.js` displays the existing error response for capacity.
3. `tests/test_web_concurrent_runs.py` covers CC-01 through CC-04, setup and
   task-creation failures, and shutdown while an adapter is cleaning up.
   `tests/serve_concurrent_reads.py` and `tests/browser_concurrent_reads.cjs`
   run the shared-process browser check.

```sh
python -m unittest discover -s tests -p 'test_web_controller.py'
python -m unittest discover -s tests -p 'test_web_concurrent_runs.py'
```

To reproduce the browser check, start the fixture and leave it running in one
terminal. Use the prepared GDUT manifest or pass an equivalent local manifest
with the catalog's evidence sources.

```sh
scratch=$(mktemp -d)
python tests/serve_concurrent_reads.py --port 18824 --data-dir "$scratch/state" \
  --knowledge .local-knowledge/gdut/manifest.json \
  --service-catalog examples/gdut-service-catalog.json > "$scratch/launch.log" 2>&1
```

With Playwright available to Node, run
`node tests/browser_concurrent_reads.cjs <launch-log>` against that log in a
second terminal. Optionally set `CHROME_EXECUTABLE` to use a system Chrome.
The log contains local bearer tokens. The driver opens separate browser
contexts for the three identities and uses simulated adapters and scripted
routing.

## Observed results

All four offline scenarios and the full 905-test offline suite passed.
Chrome verified that the fast VPN read
completed before the hosting read, a different identity could neither read the
hosting session nor cancel its run, and the UI showed capacity exhaustion with
an explicit retry. The retry succeeded after the cancellation cleanup, while
the other admitted read still returned its authorized record. Existing VPN
and hosting workflow browser regressions also passed.

In the full offline run with scripted 150 ms and 25 ms adapter waits,
serial completion was 189.6 ms, overlapping completion was 158.4 ms, and
the faster read settled 39.2 ms after the overlapping pair began. The
separate controlled cancellation scenario took 44.6 ms from stop request
to settled cleanup. These observations characterize the scripted local
workload.

## Failure recovery and repeated mixed workload

A local Chrome run verified two recovery paths. After Chrome closed, the
admitted query completed and a fresh browser recovered the single saved turn
with the same run ID. A downstream timeout produced a saved `unavailable`
result after cleanup. The third employee received 429 while cleanup occupied
the slot and could retry once it settled. The other employee's read completed.
The UI displayed Running during the timeout cleanup.

An offline ASGI run then used two slots for 16 waves with scripted routing.
Twelve waves overlapped one 60–100 ms VPN adapter wait with one 250–330 ms
hosting wait. Four waves used the configured 5 s hosting timeout with 300 ms
of injected cleanup, overlapping that cleanup with a 520 ms VPN read. Each
wave sent one capacity probe while both slots were occupied and retried after
one slot released. All waves ended with zero leases in use.

| Observation | Result |
| --- | --- |
| Start responses | 48 admitted and 16 rejected with 429 out of 64 attempts. The workload deliberately generated one rejection per wave. |
| Admitted outcomes | 28 records found, 16 expected probe lookups with no visible record, and four injected timeouts saved as `unavailable`. The injected timeout rate among the 32 hosting and VPN workload queries was 12.5%. |
| Found lookup latency, from start request to run settlement | P50 285.9 ms and P95 542.5 ms across 28 samples. Fast reads separately measured 92.2 ms and 115.4 ms. |
| Capacity recovery after timeout | Cleanup and run settlement took a median of 304.5 ms and a maximum of 306.3 ms across four samples. The first retry was submitted about 308 ms after timeout on median and was admitted in every wave. |

The ASGI measurements include scripted routing and local session writes.
They describe this fixed load mix and the injected delays.

## Closeout

The first slice is complete with two demo slots and one active run per
employee. The deployment follow-up starts when a representative read backend,
deployment topology, workload mix, and latency and availability targets are
available. Measure successful read latency, unavailable outcomes, admission
rejections, and recovery time under that workload before setting a deployment
limit. Use the existing scripted cases as the behavioral regression baseline.

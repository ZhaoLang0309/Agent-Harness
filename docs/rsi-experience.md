# RSI First Slice: Verified Recovery Experience

Status: implemented with offline mechanism acceptance on 2026-11-23.
The frozen v1 live comparison did not meet its benefit gates. Git delivery is pending.

## Fixed Source

The only source in this slice is the authorized DeepSeek edit-conflict recovery
record from 2026-11-23. The packaged
`agent_harness/memory/edit_conflict_source.json` contains the fictional task,
actual ordered tool observations, concurrent change, verified final content,
and provenance. SHA-256 is pinned in the experience module. Loading a modified
source fails.

The source model independently reread after `file_changed`, replaced the current
status, and preserved the concurrent owner change. The original controlled run
already succeeded. See [source screening](rsi-case-screening.md#authorized-model-driven-recovery-check).

## Extraction and Verification

Open **Work experience** in the toolbar and choose **Extract from verified
example**. Live mode uses the configured model once with a 60-second deadline.
Demo mode uses a scripted extractor and makes no model API call. Revalidation
uses local checks and makes no model call.

The extractor receives only the fixed learning event and a constrained JSON
schema. It proposes a title, source ID, conflict trigger, ordered recovery
steps, and all stop conditions. This first recipe type supports rereading,
checking the goal, minimally editing current content, and verifying the result.
The host validates order, source binding, and stop conditions. Permission denial,
uncertain outcomes, unclear goals, and exhausted budgets retain their precedence.

A candidate is stored before mechanism verification. Local verification checks
the source, recipe contract, and current file guard/read/edit behavior in a
temporary workspace. Passing candidates become active in a revision-checked
transaction. Model output, verification, or storage failure cannot activate an
unverified candidate. Processing may be cancelled, and server shutdown joins
owned work. Concurrent deletion prevents a pending verification from restoring
the record.

The recipe can be proposed from a successful source. The schema restricts this
slice to one recovery family; it does not validate arbitrary free-text methods.

## Storage and Lifecycle

The UI state directory contains `experiences.sqlite3`. The server supplies the
user/workspace scope already used for preferences. Clients cannot select another
owner. There is one row per fixed source and scope; repeated extraction returns
the existing result. Deleted rows remain tombstones and repeated extraction does
not restore them.

States are candidate, active, inactive, stale, and deleted. A verification failure
leaves a candidate inactive with a reason. The UI exposes Stop using, Revalidate,
and Delete. A trusted evaluator can stop a record with a verified-counterexample
reason through the same lifecycle API; automatic counterexample judging is a
subsequent slice.

Hashes of the source and relevant tool, dispatcher, runtime, recovery-policy,
and recipe-contract dependencies determine compatibility. A mismatch stops
future reuse and marks the record stale. Revalidation checks the current local
mechanism before recording new dependency versions.

## Reuse

At run start, the UI adapter selects at most one active compatible experience
when the current message concerns editing and the available tools include read
and edit. Matching uses a bounded initial task-type filter. The selected recipe
is a conditional suggestion for handling a future conflict. Current goals,
observations, permissions, policy, and budgets take precedence.

Only validated action descriptions enter transient request context. The title
and raw source transcript do not become model instructions. Each run's selected
revision is saved in application diagnostics. Ongoing runs retain their snapshot;
stop/delete affects subsequent runs. Historical snapshots remain available.
The source is an explicitly selected learning artifact; this flow does not
search arbitrary previous sessions.

Knowledge-only conversations have no file editing tools, so this experience
is not selected there. The standalone memory modules can be used by other
adapters; this slice wires them into the browser UI.

## Mechanism Acceptance

The full offline suite passed 851 tests, including 16 experience-specific checks.
These cover source tampering, recipe constraints, repeated extraction, persistence,
isolation, invalid output, cancellation, deletion during verification, revalidation,
dependency invalidation, request-only snapshots, unrelated tasks, and tool denial
with an experience present.

Browser acceptance used the offline demo with real SQLite and local mechanism
verification. It covered source inspection, extraction, verification display,
new-session selection, stop, revalidation, deletion, history after reload,
failure feedback, responsive layout, and restart persistence of deletion.
Existing preference and workspace approval browser checks passed. The actual
local BGE knowledge pipeline also passed its scripted-answer browser regression.

An offline source/wheel build verified inclusion of the pinned source and
experience UI asset. The source archive also contains the mechanism tests.

## Actual Benefit

Local recipe replay and scripted extraction verify the mechanism. The separate
live comparison evaluated the effect of injecting the recovery recipe.

The [v1 benefit results](rsi-benefit-protocol.md#live-comparison-results) record
36 reviewed DeepSeek runs. One conflict pair improved, with no call savings
across jointly successful conflict pairs. One read-only control failed in B
without experience injection. The frozen benefit gates were not met. The
experiment is recorded in the report and does not write back to experience
storage.

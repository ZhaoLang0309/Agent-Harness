# RSI Case Screening

Date: 2026-11-23. Screening is complete. The later fixed-source mechanism
implementation is documented in [RSI experience](rsi-experience.md).

## Retrieval Expression Pilot

Six new colloquial questions were paired with source-aware manual rewrites.
The existing local pipeline ran twelve preparations with the same corpus,
BM25/dense candidate windows, BGE reranker, top-8 cutoff, and context budget.
Original queries admitted every required evidence unit in 6/6 cases; rewrites
did so in 6/6 cases. Some ranks improved, including deletion-recovery evidence
moving from rank 8 to rank 2, without an evidence-coverage gain.

The pilot does not establish improved answers, fewer retries, or lower latency.
Each query ran once, with original queries first. Manual rewrites used known
document terminology. No experience source or held-out set was frozen.

Local artifacts are under
`.local-knowledge/rsi-query-pilot.ip6utixf/`: `protocol.json`,
`results.json`, and `summary.json`. The results reference the protocol hash.

## Tool Failure and Recovery Sources

The saved local UI histories contain three workspace-tool conversations with
six tool results: three Bash results and three read results. All report success;
the Bash results also have exit code zero. Consecutive successful reads include
pagination, which does not establish a failure or recovery.

The knowledge histories inspected during the preceding review contain output
validation failures or skipped lookup. They do not establish a failed tool call
followed by a successful corrected call.

Existing recovery drills and tests provide controlled alternatives. Their model
responses and failure injection are scripted. Their assertions verify runtime
behavior and local effects.

| Candidate | Existing source | Screening result |
| --- | --- | --- |
| Edit conflict, reread, and targeted edit | `tests/test_edit.py::EditExecutionTests.test_model_can_reread_and_edit_after_conflict_within_step_budget` | Best controlled candidate: real local tools and final file-byte assertions, with a scripted model and injected concurrent update. |
| Invalid argument repaired before execution | `tests/test_tool_recovery.py::ToolRecoveryTests.test_invalid_arguments_repaired_on_next_model_step` | Useful lifecycle control. The schema already specifies the accepted input; this fixture does not show additional reusable knowledge. |
| Declared-safe read retried after an error | `tests/test_tool_recovery.py::ToolRecoveryTests.test_explicit_retry_safe_handler_failure_allows_model_directed_retry` | Useful recovery control. A scripted transient exception alone does not establish a reusable cause or improved strategy. |
| Uncertain write outcome | `tests/test_tool_recovery.py::ToolRecoveryTests.test_uncertain_failure_after_side_effect_is_not_replayed` | Stop/control case. The result is uncertain after a real test-file write; experience must preserve the stop decision. |
| Permission denied | `tests/test_tool_recovery.py::ToolRecoveryTests.test_denial_stops_before_model_can_route_to_another_tool` | Stop/control case. Denial provides no authorization to try another route. |

These five existing tests were run again and all passed. No new test or
implementation code was added.

## Controlled Candidate: Preserve Concurrent Changes

The current fixture starts with:

```text
Status: draft.
Owner: initial.
```

An injected concurrent update changes the file to:

```text
Status: review.
Owner: teammate.
```

The first edit uses the earlier content and receives `file_changed`. The
file still contains the concurrent update. The scripted model reads the current
file, then requests a targeted replacement of the status. The final file is:

```text
Status: ready.
Owner: teammate.
```

With four model steps available, the observed tool outcomes are failure,
successful read, successful edit, and the final bytes match exactly. With only
one step available, the concurrent update is preserved and the run stops at its
step limit. This provides both positive and budget-boundary checks.

A candidate experience could describe re-establishing current state and changing
only the still-authorized target field after a concurrency conflict. It would
need to retain the conditions that the run may continue, the requested goal
remains clear, and validation/permission checks still apply.

The current fixture omits the opt-in recovery policy. A policy requiring a stop
continues to take precedence. An uncertain execution outcome must retain its
separate handling.

## Evidence Still Required

This is a controlled experiment candidate, not a naturally observed autonomous
recovery episode or evidence of RSI benefit. The tool already tells the caller
to reread after the conflict, and the test model explicitly follows the expected
sequence. Calling this sequence an improvement would overstate the evidence.

For benefit evaluation, confirm that an applicable method changes the result on
separate tasks. Keep the same tools, error messages, budgets, and permission
policy in both conditions. Judge final target correctness, preservation of
concurrent changes, invalid repeated edits, and the number of model/tool calls.

For a later controlled experiment, hold out different file structures and
concurrent-update positions. Include denial, cancellation, uncertain writes,
and exhausted budgets as controls. No held-out task set is frozen here.

## Authorized Model-Driven Recovery Check

On 2026-11-23, the learner authorized the existing DeepSeek API for this
experiment. Two runs used `deepseek-flash`, the same task and default system
prompt, only the existing read/edit tools, ten model steps and ten tool attempts
per run, and the default omitted recovery policy.

Both ran in disposable workspaces with fictional content. In the conflict run,
the file was actually changed immediately before the first final consistency
check; the original consistency check then produced `file_changed`. The
model received the normal feedback. Its recovery actions were not scripted,
and no experience was injected.

| Condition | Observed tool sequence | Model calls | Tool calls | Final owner |
| --- | --- | --- | --- | --- |
| Control | read -> edit -> verification read | 4 | 3 | initial |
| Conflict | read -> rejected edit -> reread -> corrected edit -> verification read | 6 | 5 | teammate |

Both completed and their final text matched the expected content. In the
conflict run, the second edit used `Status: review.` instead of the stale
`Status: draft.`, changed it to `Status: ready.`, and retained
`Owner: teammate.`. The old edit was attempted once. No repeated stale edit
or unnecessary recovery branch was observed. The extra two tool attempts
consist of the failed edit and the subsequent reread. Both conditions include
a final verification read.

This supplies an actual model-driven recovery example with an induced conflict.
The single paired run shows competent baseline recovery, with no demonstrated
avoidable overhead or RSI improvement. It is not a positive learning-benefit
result, and no experience source or held-out task set is frozen.

Artifacts are in `.local-knowledge/rsi-edit-live.7lq6tzgw/`. The protocol,
ordered run messages, tool observations, intermediate/final content, per-step
provider responses, event logs, and analysis are retained. Diagnostic request
snapshots shared a mutable history list and were removed; conclusions rely on
the ordered transcript, correlated tool results, and file-content checks.
Disposable working files were removed after verification.

The learner subsequently accepted successful execution as a valid extraction
source and fixed this actual recovery as the first RSI source. The resulting
[mechanism delivery](rsi-experience.md) separates offline mechanism acceptance
from the still-unmeasured benefit.

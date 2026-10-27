# Bounded Tool Recovery

## Entry Points and Ownership

I1 adds an opt-in ToolRecoveryPolicy to run_agent and run_agent_async:

```python
from agent_harness.tool_recovery import ToolRecoveryPolicy

policy = ToolRecoveryPolicy(max_recoveries=2)
# Pass tool_recovery_policy=policy to either runtime entry point.
```

Omitting the policy preserves existing behavior. The CLI flag
`--max-tool-recoveries N` enables it for run/chat in sync, async, or stream mode.
N is a strict nonnegative integer. The policy is immutable; each runtime
invocation creates a fresh ToolRecoveryState. Completed-session continuation
starts a new ledger and recovery budget. No session format change is needed.

| Module | Responsibility |
| --- | --- |
| tool_recovery.py | Recovery policy, failure decisions, successful-action ledger |
| tool_registry.py | Caller-owned retry_safe capability on tool definitions |
| dispatch.py / async_dispatch.py | Preserve failure origin, check replay before handler entry, record outcomes |
| agent_loop.py / async_agent_loop.py | Emit decisions on the caller thread and stop/continue model orchestration |
| run_state.py | Pair unattempted calls with skipped feedback before termination |
| examples/recovery_drill.py | Seven scripted, model-free scenarios with optional lifecycle traces |

## Decisions

| Observation boundary | Decision with recovery enabled |
| --- | --- |
| Invalid JSON/arguments or unknown tool before handler entry | Permit a model-directed repair if recovery budget remains |
| Permission policy denial or OS permission failure | Stop; do not ask the model to route around denial |
| Expected handler failure with retry_safe=False | Stop because execution outcome may be uncertain |
| Expected handler failure with retry_safe=True | Permit a model-directed repair if budget remains |
| Repeated successful action with retry_safe=False | Block the handler and stop |
| Unsupported async tool in sync runtime | Stop |
| Programming error, policy exception, invalid policy return | Preserve exception propagation |
| Cancellation or incomplete/failed model response | Preserve the existing runtime boundary |

Origin matters: a ValueError from input validation and a ValueError after handler
entry both produce invalid_arguments feedback, but only the former is known to
precede execution. Recovery records that distinction directly from the dispatcher
rather than inferring it from an error string or model suggestion.

A repair means returning the existing correlated tool feedback to the next
model request. The model must issue a new action; the dispatcher does not replay
the call, repair JSON, escalate permissions, or add tool retry/backoff loops.
The original feedback code/message is retained. Successful tools in a mixed
batch are not rerun by runtime recovery.

Each permitted repair consumes one recovery allowance, including multiple errors
in one batch. Success does not reset that total. Once the allowance is exhausted,
the next repairable failure terminates with tool_recovery_exhausted. A zero
allowance therefore stops at the first repairable failure. Nonrepairable failures
and blocked replays terminate with tool_recovery_stopped independently of the
remaining allowance. Existing model-step/tool-call limits still apply; whole-batch
tool budget rejection occurs before dispatch and recovery decisions.

## Safety Declarations and Replay Keys

ToolRegistry.register(..., retry_safe=True) is a declaration by trusted caller
code that repeating this tool is safe, including after expected execution
failures. It is not supplied by model arguments, prompts, or server metadata.
It is preserved by registry selection and is not sent as a model tool parameter.
The built-in read tool declares it; edit, Bash, and MCP wrappers default to False.
Safe tools can repeat successful observations, such as rereading a file after
another tool changes it. Mislabeling a tool can permit repeated side effects.

For other tools, the ledger key is the registered name plus canonical JSON of
validated arguments, including defaults and sorted object keys. Whitespace,
object-key order, or a new tool-call ID cannot bypass that key. Capture happens
before handler entry, so handler mutation of its argument object cannot change
the recorded action. Only a successfully serialized return marks success.
Different validated arguments represent distinct actions.

This is a per-run duplicate guard, not durable exactly-once execution. It does
not recognize equivalent shell commands, path aliases, alternative tools, or
duplicates across runs/processes. It does not undo an earlier side effect. An
unacknowledged remote action is not assumed safe merely because an error was
returned. The conservative stop on an uncertain failure prevents this runtime
from autonomously issuing a follow-up action in that run.

## Counters, History, and Events

An attempted dispatch still increments tool_calls and emits tool_started then
tool_finished even when validation, denial, or replay protection prevents the
handler from running. Handler execution count is a different measure. Remaining
unattempted calls after a recovery stop receive tool_recovery_skipped messages,
consume no tool attempts, and emit no tool lifecycle events. Every assistant
tool request retains a correlated result before the run terminates.

A tool_recovery event follows tool_finished for each failure decision or blocked
replay. It contains run_id, step, call_id, name, error_code, action, and
recoveries_used. Actions are repair, stop, or replay_blocked. Events contain no
argument values or raw exception details. They serialize through existing JSONL
tracing, and observers execute in the same thread as normal runtime events,
including when validation/handlers run in a worker.

Cooperative cancellation takes precedence over a pending recovery termination;
remaining calls receive cancelled feedback. External cancellation still joins
owned work and propagates CancelledError without fabricating a finished result.
Partial streams never reach tool dispatch or consume tool recovery allowance.
Model retries remain separate: they do not repeat tools or consume this allowance.
Only completed runs can be saved; a recovery stop leaves an existing CLI session
file unchanged. Run-mode recovery stops use exit code 2. Chat retains completed
history and returns to its prompt.

## Offline Interview Drill

These commands use scripted model responses and temporary local workspaces. They
do not construct a provider client, require credentials, or call a model service:

```bash
uv run --locked python examples/recovery_drill.py --scenario repair
uv run --locked python examples/recovery_drill.py --scenario uncertain --trace-file recovery.jsonl
```

Available scenarios: repair, exhausted, denied, uncertain, replay, safe_failure,
and partial. Each command prints a JSON summary and checks its expected terminal
reason, handler count, and actual file-effect count. Exit 0 means the scripted
scenario behaved as expected; it is not evidence of real-model recovery quality.
The fixture removes its temporary workspace at exit; an explicitly selected
trace file remains available for inspection.

The uncertain scenario writes one line, raises OSError to simulate a lost
acknowledgement, and stops with one handler call and one effect. The replay
scenario supplies the same successful action again and blocks it before a second
handler call. The partial scenario interrupts tool-argument streaming and produces
no handler calls or file effects. Its summary has null response counters because
the model exception propagates without an AgentRun.

For an interview walkthrough, explain the distinction between a model request,
a completed model response, a dispatcher attempt, an actual handler call, and an
external effect. Then explain why increasing retry counts would not resolve
uncertain execution outcomes, and where durable idempotency would belong.

## Verification

The I1 increment adds 40 offline checks: 23 sync, 9 async, 4 CLI, 3 drill tests
(covering all seven scenarios), and one real local MCP disconnect integration.
The full suite contains 630 tests. Cases cover safe/unsafe execution boundaries,
default-normalized fingerprints and mutation, mixed-batch pairing, budgets,
fresh/concurrent ledgers, event order/serialization/thread ownership, session
preservation, partial streaming, cancellation cleanup, and sync/async parity.
No real provider API or remote CI is used; evaluation remains paused.

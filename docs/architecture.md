# Runtime Architecture

The synchronous runtime is organized by ownership rather than by feature milestone. This refactor preserves the P4 behavior and CLI/session contracts; it does not introduce permissions, async execution, or evaluation.

## Reading Order

Start with these files in VS Code:

| Order | File | Responsibility |
| --- | --- | --- |
| 1 | `src/agent_harness/agent_loop.py` | Read the orchestration: prepare a run, request a response, classify it, dispatch a bounded tool batch, and finish. |
| 2 | `src/agent_harness/run_state.py` | Own per-run history, counters, usage, cancellation feedback, and construction of normal outcomes/finished events. |
| 3 | `src/agent_harness/model_call.py` | Own request attempts, failure classification events, retry budgets, backoff, and adapter timing. |
| 4 | `src/agent_harness/dispatch.py` | Parse and validate one tool call, execute its handler once, and serialize correlated success or expected-error feedback. |
| 5 | `src/agent_harness/history.py` | Copy/trim completed conversation history and serialize assistant messages without executing anything. |
| 6 | `src/agent_harness/cli.py` | Assemble clients, tools, trace storage and sessions; bridge SIGINT; display command results. |
| 7 | `src/agent_harness/cli_args.py` | Define argument parsing and defaults without constructing resources. |

`usage.py` provides immutable usage snapshots and their accumulation. `retry.py` provides the validated retry policy and cancellable waiting. Provider transport remains in `providers/`, while tool registration and handlers remain in `tool_registry.py` and `tools/`.

## One Run

`run_agent()` copies the caller's tool context and obtains history from `history.prepare_messages()`. A `RunState` belongs to that invocation only. Configuration, the registry, cancellation, and the model remain caller-supplied.

For each step, `model_call.generate_with_retries()` returns a response with its attempt number and adapter elapsed time, returns `None` on cooperative cancellation, or propagates a terminal exception. Tools execute only after a successful model response and stay outside the retry loop.

The loop records response counters and usage before emitting the response event, then appends the assistant message. Response classification precedes the post-response cancellation checkpoint so incomplete responses retain their existing precedence. A final response finishes directly; a tool response must pass the whole-batch budget check before any handler executes.

Each dispatched tool records its started event, appends feedback, then emits its finished event. Cancellation preserves already executed observations and adds matching failure feedback for pending calls. The final allowed model step still executes an admissible tool batch before ending with `max_steps_exceeded`.

`RunState.finish()` constructs the `AgentRun` and matching finished event from the same fields. `RunState.cancel()` first appends skipped-tool feedback and uses that shared finish path. These methods replace repeated bundles of history, counters, run ID, usage, and observer arguments in every exit branch.

## Boundaries and Compatibility

- `AgentRun` is defined in `run_state.py`; the existing import from `agent_harness.agent_loop` still works. Persistence imports the outcome directly and no longer depends on the orchestration module.
- `execute_tool_call` is defined in `dispatch.py` and remains available from `agent_harness.agent_loop`.
- Private helpers previously imported by tests have moved to their owning modules or become `RunState` methods. Tests now patch timing/backoff in `model_call.py`.
- `RunState` is runtime bookkeeping, not a new persisted session model. Session version 1 and usage coverage rules are unchanged.
- Observers remain synchronous and exceptions propagate. They do not authorize tool execution or control permissions.
- CLI argument parsing remains accessible as `cli.parse_args`. `cli.main()` uses one `ExitStack`: the model closes before the trace writer, including error and interrupt paths.

## Inspecting the Diff

In VS Code, compare the refactor commit with its parent, starting with `agent_loop.py` and `cli.py`. Open the new modules alongside them to follow the moved responsibilities. For future uncommitted changes, use Source Control; new untracked modules appear separately until staged.

The refactor is separate from P5 feature work. The project-local `.codex/config.toml` is preserved outside the refactor commit.

## Verification

All 288 offline tests pass. Existing behavioral assertions remain in place; tests of removed private finish/cancel helpers now exercise the corresponding `RunState` methods and retain history, counter, usage, and event checks. No tests are skipped or deleted.

An additional comparison with the committed pre-refactor loop covers 11 scenarios: direct completion, a tool round trip, step exhaustion, incomplete response, cancellation before dispatch and at request/response/tool checkpoints, retry recovery, retry exhaustion, and an unexpected model exception. Outcomes, histories, event payloads/order, usage, and request counts match after normalizing run IDs and elapsed time. This is focused equivalence evidence, not a claim about all possible inputs or provider reliability. No provider API requests were made.

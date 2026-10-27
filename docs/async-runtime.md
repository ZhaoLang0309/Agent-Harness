# Async Runtime and Cancellation Ownership

## Entry Points

Both runtime drivers now share runtime_controller.RunController for state
transitions and take a structural registry snapshot per invocation. Model/tool
awaiting and external cancellation propagation remain in the async driver;
native task/worker/stream cleanup retains its existing ownership. Async CLI
output and completed-session handling share cli_output/cli_session with the sync
CLI. See [Foundation Consolidation](foundation-refactor.md).

`async_agent_loop.run_agent_async()` is the async Python entry point. It takes the same configuration, context, registry, history, observer, permission policy, and estimator arguments as run_agent(), with an AsyncChatModel instead of ChatModel. Await it to obtain the existing AgentRun. RunLimits, event types, provider usage, and version-1 sessions are shared with the synchronous path.

`AsyncChatModel.generate(messages, *, tools=None)` is an async protocol returning a complete ChatCompletion. It does not require inheritance or a close method, so fake models remain simple. `AsyncDeepSeekModel` uses the SDK's async client, disables SDK retries, and exposes aclose plus an async context manager. Both provider adapters use providers/errors.py's public classify_api_error function. No private compatibility alias remains in the synchronous adapter.

The CLI defaults to the synchronous runtime; --async, --stream, or --mcp-config selects async execution. The async Python API supports stream=True with an optional provisional text callback; see [Streamed Responses](streaming.md). Native async tools now use the same registry, shared validation/permission preparation, and cancellable operation ownership. See [Tool Integrations and Explicit Instructions](tool-integrations.md) for CLI, MCP, and instruction loading.

## Model Client Ownership

The creator owns the model client. run_agent_async does not close an injected model, including on cancellation or failure. When sharing one client across concurrent runs on an event loop, finish or cancel and await those runs before closing the client.

The following is a live-provider example; running it makes model requests and is not part of offline verification:

```python
import asyncio
from pathlib import Path

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.providers.async_deepseek import AsyncDeepSeekModel
from agent_harness.tool_registry import ToolContext, ToolRegistry


async def main() -> None:
    async with AsyncDeepSeekModel() as model:
        result = await run_agent_async(
            user_input="Reply with a brief greeting.",
            system_prompt="Answer clearly.",
            model=model,
            context=ToolContext(Path.cwd()),
            tool_registry=ToolRegistry(),
            limits=RunLimits(),
        )
        print(result.answer)


if __name__ == "__main__":
    asyncio.run(main())
```

## Cancellation Contracts

Each run uses the supplied threading.Event or creates a fresh one. A copied ToolContext receives that signal; the original context is not modified. Do not substitute asyncio.Event: existing synchronous tools and policies need the thread-safe signal. Signals are never cleared by the runtime. Sharing one signal deliberately couples cancellation; default signals are independent.

| Trigger | Result | Completion boundary |
| --- | --- | --- |
| cancel_event.set() | AgentRun with termination_reason=cancelled and a normal run_finished event | Owned request tasks and started tool work have settled |
| External task.cancel() or an enclosing asyncio timeout | CancelledError propagates after cleanup; no normal result or run_finished is fabricated | The run signal is set, and awaited owned work has settled |
| Ordinary terminal error | Existing exception propagates | Helper-owned tasks are joined and their exceptions retrieved |

`await_cancellable(operation, *, cancel_event)` accepts a factory creating a new coroutine, not a pre-created coroutine or shared Task. It owns the operation task and a signal watcher. A pre-set signal prevents factory invocation. If the signal wins, it cancels and joins the operation before raising the internal OperationCancelled control signal. The request layer converts that signal to its cancellation outcome; it does not emit model_failed or retry it. External CancelledError propagates through cleanup. Repeated cancellation cannot abandon the helper's cleanup task.

If the model operation is already finished when both operation and watcher are ready, its response or error is observed first. A returned response is counted and its usage/history retained before the loop handles cancellation. A completed terminal error still propagates after model_failed. Incomplete-response classification retains its precedence over response-observer cancellation. Cancelling a local request cannot guarantee that remote generation or billing stops, and cancellation does not undo tool side effects.

## Synchronous Tools in an Async Run

Native async tools are now also supported. Their preparation/approval runs in
the owned worker, followed by cancellable handler execution on the event loop.
Shared feedback helpers avoid duplicating error semantics. Local MCP sessions
have a separate owner task so SDK scope entry/exit remain paired under repeated
cancellation. See [Tool Integrations](tool-integrations.md) for lifecycle limits.

`execute_tool_call_async()` reuses the existing ToolRegistry and synchronous dispatcher through run_sync_owned(). Parsing, argument validation, permission policy, and handler execution run together in an owned worker. Model and tool lifecycle observers run in the event-loop thread. Permission policies used by this entry point must support worker-thread invocation; callers own any shared mutable policy state.

`run_sync_owned()` uses asyncio.to_thread() and shields its worker task. External cancellation sets the operation's signal and joins the worker before rethrowing. It does not cancel the task representing a still-running thread or report that the thread has stopped prematurely. A cooperative signal relies on the tool/policy to observe it and return. A noncooperative synchronous handler can delay cancellation until it finishes; there is no Python-thread hard-stop guarantee, and timeout duration can therefore be exceeded during cleanup.

Before tool dispatch, the loop checks cancellation and the whole-batch budget. A started call consumes one tool attempt. After each returned tool message, it records the observation and emits tool_finished before handling cancellation of remaining calls. Ordinary cancelled results preserve completed observations and correlated cancellation feedback for unexecuted call IDs. External task cancellation returns no partial AgentRun.

Bash observes the same run signal and uses its existing POSIX process-group termination, output draining, and reaping logic. Async cancellation waits for that worker to finish. The event loop remains available while the tool is running; this is not execution isolation.

## Retry, Context, and Observer Boundaries

The async request layer uses the existing retry policy, delay calculation, safe failure conversion, and attempt events. Retry delay awaits asyncio.sleep and checks cooperative cancellation. Waiting requests and backoff yield to peer tasks. Failed attempts add no model response count or provider usage. Tools, permissions, and context compaction stay outside retries.

Context preparation reuses the shared implementation before each logical model step. Estimators and observers remain synchronous callbacks in the event-loop thread and must be short and nonblocking. Exceptions propagate according to their existing boundaries. Calling a blocking estimator or observer directly can delay all tasks on that loop. No async callback autodetection is provided.

RunState, histories, counters, generated run IDs, default signals, and helper-owned tasks are separate per invocation. Cleanup only joins tasks created by that helper; it does not enumerate and cancel global event-loop tasks. A shared model client is not closed when one run is cancelled. Concurrent registry mutation is outside this contract.

## Verification

At the P9a checkpoint on 2026-10-26, all 495 offline tests passed with none skipped. The 38 async tests cover SDK mocks and ownership helpers, unpatched end-to-end request/retry/tool execution, cancellation races, repeated cancellation, default-signal and shared-client run isolation, synchronous/async result and normalized event equivalence, compaction reuse, and original exception propagation. Two real Bash tests verify that cooperative and external cancellation reap parent and child processes before completion; neither required the emergency watchdog.

All 495 tests also passed from an extracted source archive against its wheel rebuilt and installed with locked dependencies in a fresh non-editable environment. Async imports, four outside-checkout CLI/module help commands, and dependency consistency checks passed. No real model API was called. Remote CI and live async provider behavior were not exercised, and no Git commit was created for this acceptance.

P9b extends this evidence to 551 passing tests in both setups, including 56 streaming checks. await_cleanup additionally owns and joins stream-close work when cancellation arrives during normal exit; it does not cancel that cleanup operation. Default complete-response behavior remains covered alongside streamed collection. See [Streamed Responses](streaming.md) for payload-dependent retry, callback-error origin, usage, and stream cleanup contracts. No real model API or remote CI was used.

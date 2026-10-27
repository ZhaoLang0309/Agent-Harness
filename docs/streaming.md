# Streamed Responses

## Python API

`run_agent_async(..., stream=True, on_text_delta=handler)` collects streamed text and tool calls while retaining the existing AgentRun result. Default stream=False uses the complete-response path. The synchronous runtime is unchanged. The CLI now exposes --stream through its optional async path; provisional text appears once and remains separate from lifecycle traces. See [Tool Integrations and Explicit Instructions](tool-integrations.md).

AsyncStreamingChatModel extends AsyncChatModel with `stream(messages, *, tools=None)`, returning an async context manager yielding an async iterator of SDK ChatCompletionChunk values. The stream factory is called with `async with`, not awaited directly. Both request helpers and the run entry point reject unsupported streaming models, non-boolean mode values, non-callable callbacks, or a text callback supplied with stream=False before request/context events.

AsyncDeepSeekModel supports both modes. Its streaming request sets stream=True and stream_options.include_usage=True while retaining SDK retries disabled and thinking disabled. It normalizes API errors from opening/reading the stream, not exceptions raised by its consumer. The creator continues to own the model client; closing an individual response never closes that client.

This example makes real provider requests if run; it was not executed during offline verification:

```python
import asyncio
from pathlib import Path

from agent_harness.async_agent_loop import run_agent_async
from agent_harness.config import RunLimits
from agent_harness.providers.async_deepseek import AsyncDeepSeekModel
from agent_harness.stream_types import ModelTextDelta
from agent_harness.tool_registry import ToolContext, ToolRegistry


def display(delta: ModelTextDelta) -> None:
    print(delta.text, end="", flush=True)


async def main() -> None:
    async with AsyncDeepSeekModel() as model:
        result = await run_agent_async(
            user_input="Explain cooperative cancellation briefly.",
            system_prompt="Answer clearly.",
            model=model,
            context=ToolContext(Path.cwd()),
            tool_registry=ToolRegistry(),
            limits=RunLimits(),
            stream=True,
            on_text_delta=display,
        )
        print()
        print(f"Termination: {result.termination_reason}")


if __name__ == "__main__":
    asyncio.run(main())
```

## Provisional Text and Lifecycle Events

ModelTextDelta is a frozen dataclass with run_id, step, attempt, and text. The synchronous presentation callback receives each accepted nonempty text fragment, preserving whitespace and Unicode. It executes in the event-loop thread and must be short and nonblocking. Different model steps, including text preceding tool requests, are distinguished by their correlation fields. Callback absence does not disable streaming assembly or its safety boundaries.

Text is provisional until the complete response is collected. A cancelled or failed stream may have displayed text without producing a response, final answer, history message, or usage. Consumers should use AgentRun.answer for the committed answer and the lifecycle outcome for completion status.

ModelTextDelta is not part of AgentEvent. Existing lifecycle/JSONL events do not automatically include generated text or tool argument fragments. ModelRequestEvent identifies the whole attempt; ModelResponseEvent is emitted once only after complete assembly and successful stream closure. Invalid configuration and observer failures do not fabricate provider-failure events.

## Assembly and Commit Boundary

StreamAccumulator is created anew for each attempt. It accepts one choice at index 0, checks stable response id/model/created metadata, and concatenates text. Explicit empty content remains distinct from absent content. Tool fragments are grouped by nonnegative index, allowing interleaved arrival; function names and raw argument strings are concatenated independently. IDs/types remain consistent, and final tool indices must be contiguous with unique IDs and complete function structure.

The assembler does not parse argument JSON. A complete tool call with invalid JSON reaches the existing dispatcher and returns invalid_arguments feedback. An unclosed stream, missing terminal frame, conflicting metadata/usage, unsupported delta, or incomplete tool structure raises a safe, non-retryable invalid_response without exposing raw fragments in the error message. A structurally valid length/content_filter response is handed to the existing loop as model_incomplete and executes no tools.

Usage can arrive on the terminal choice or on an SDK-style empty-choices trailer after termination. Identical repeated usage is counted once; conflicting reports and early usage are rejected. Missing usage remains None, and reported zeroes remain reports. Estimates and partial-stream counters never fill missing usage.

collect_stream_response owns only local assembly state. It reads to normal EOF, exits the stream context, and finalizes one ChatCompletion before the loop records history/counters/usage or considers tool execution. Even fully parseable tool arguments and an already-seen terminal frame cannot trigger a handler while EOF or stream closure is still pending. Callback-requested cancellation is checked before further reading and prevents commit of that partial attempt.

## Failures, Retries, and Cleanup

StreamAttemptError carries the original exception and whether semantic payload was accepted. Role-only/empty-text chunks do not mark progress; nonempty text or tool-call fragments do. Retry follows the existing policy only before such progress. After progress, failures propagate without automatic replay, even if the presentation callback is absent. The model_failed event retains the original error's retryable classification; that flag does not override the no-replay rule or the retry budget.

StreamObserverError identifies presentation failures. The request layer propagates its original exception without model_failed or model_retry, even when the observer itself raised a ModelError. Existing request observers retain their original error boundary. Tools, permissions, and context accounting/compaction stay outside attempts and are not repeated on a safe pre-payload retry.

P9a cancellation ownership remains in effect. The complete collection operation runs under await_cancellable, including open/read/exit. Cooperative cancellation returns cancelled with earlier committed observations and pending-call feedback; external Task.cancel sets the run signal and propagates CancelledError without a normal finished event. Partial text/tool calls are discarded, previous completed runs/sessions are unchanged, and unrelated concurrent streams remain active.

The SDK adapter closes both its iterator and response on normal exit, consumer failure, or cancellation. await_cleanup shields and joins the async close operation, including cancellation arriving after normal EOF while close is already running. Repeated cancellation cannot detach this cleanup task. Normal close errors propagate before response commit. When consumer failure and cleanup failure coincide, the consumer failure remains primary and receives a safe cleanup note; external cancellation remains cancellation. The collector also preserves observer/control origin if a custom context manager replaces the body exception during exit. Custom streaming models must implement cancellation-safe resource cleanup as part of their stream context contract.

Cancellation cannot retract already displayed text, undo earlier tool effects, or guarantee that remote provider generation/billing stops. Native async tool registration, stream output in the CLI, multiple choices, audio, refusal, legacy function-call deltas, and semantic summarization are outside this slice.

## Verification

On 2026-10-26, all 551 offline tests passed without skips, including 56 streaming checks: 18 assembly, 28 runtime, and 10 SDK transport tests. Streaming tests also passed with RuntimeWarning treated as an error. Coverage includes interleaved calls, Unicode/empty text, both usage placements, malformed EOF/frames, provisional-state isolation, no early tools, retries before/after payload, observer-error identity, repeated cancellation during read/close, concurrent stream isolation, session round trips, normalized complete/stream lifecycle equivalence, and unchanged default behavior.

All 551 tests also passed from an extracted source archive against its wheel rebuilt and installed with locked dependencies into a fresh non-editable environment. Stream imports, four outside-checkout CLI/module help commands, and dependency consistency checks passed. No real provider API was called, remote CI was not run, and no Git commit was created for this acceptance.

import time
import asyncio
from threading import Event
from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessageParam,
    ChatCompletionToolParam,
)

from agent_harness.event import (
    AgentEventHandler,
    ModelRequestEvent,
    ModelRetryEvent,
)
from agent_harness.providers.base import AsyncChatModel, ModelError
from agent_harness.retry import RetryPolicy, retry_delay_seconds
from agent_harness.model_call import model_failed_event
from agent_harness.validation import validate_nonnegative_finite_seconds
from agent_harness.async_support import OperationCancelled, await_cancellable
from agent_harness.stream_response import collect_stream_response
from agent_harness.stream_types import (
    ModelTextDeltaHandler,
    StreamAttemptError,
    StreamObserverError,
    validate_stream_options,
)

async def wait_for_retry_async(
        *,
        delay_seconds: float,
        cancel_event: Event | None
) -> bool:
    delay_seconds = validate_nonnegative_finite_seconds(delay_seconds)
    if cancel_event is not None and cancel_event.is_set():
        return False
    deadline = time.monotonic() + delay_seconds
    while True:
        if cancel_event is not None and cancel_event.is_set():
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        await asyncio.sleep(min(remaining, 0.1))

async def generate_with_retries_async(
    *,
    model: AsyncChatModel,
    messages: list[ChatCompletionMessageParam],
    tools: list[ChatCompletionToolParam],
    run_id: str,
    step: int,
    retry_policy: RetryPolicy,
    on_event: AgentEventHandler | None = None,
    cancel_event: Event | None = None,
    stream: bool = False,
    on_text_delta: ModelTextDeltaHandler | None = None,
) -> tuple[ChatCompletion, float, int] | None:
    stream_model = validate_stream_options(model=model, stream=stream, on_text_delta=on_text_delta)
    cancel_event = (
        cancel_event
        if cancel_event is not None
        else Event()
    )
    for attempt in range(1, retry_policy.max_retries + 2):
        if cancel_event is not None and cancel_event.is_set():
            return None
        if on_event is not None:
            on_event(ModelRequestEvent(run_id=run_id, step=step, attempt=attempt))
        if cancel_event is not None and cancel_event.is_set():
            return None
        start_time = time.perf_counter()
        try:
            if stream_model is None:
                response = await await_cancellable(
                    lambda: model.generate(messages=messages, tools=tools),
                    cancel_event=cancel_event,
                )
            else:
                response = await await_cancellable(
                    lambda: collect_stream_response(
                        model=stream_model, messages=messages, tools=tools,
                        run_id=run_id, step=step, attempt=attempt,
                        cancel_event=cancel_event, on_text_delta=on_text_delta,
                    ),
                    cancel_event=cancel_event,
                )
        except OperationCancelled:
            return None
        except StreamObserverError as error:
            raise error.original from None
        except Exception as error:
            failure = error.original if isinstance(error, StreamAttemptError) else error
            has_payload = isinstance(error, StreamAttemptError) and error.has_payload
            elapsed_time = time.perf_counter() - start_time
            if on_event is not None:
                on_event(model_failed_event(
                    error=failure,
                    run_id=run_id,
                    step=step,
                    elapsed_seconds=elapsed_time,
                    attempt=attempt
                ))
            if not (
                isinstance(failure, ModelError)
                and failure.retryable is True
                and attempt <= retry_policy.max_retries
                and not has_payload
            ):
                if failure is error:
                    raise
                raise failure from None
            if cancel_event is not None and cancel_event.is_set():
                return None
            delay = retry_delay_seconds(retry_number=attempt, policy=retry_policy)
            if on_event is not None:
                on_event(ModelRetryEvent(
                    run_id=run_id,
                    step=step,
                    attempt=attempt,
                    delay_seconds=delay,
                ))
            if not await wait_for_retry_async(delay_seconds=delay, cancel_event=cancel_event):
                return None
            continue
        return response, time.perf_counter() - start_time, attempt

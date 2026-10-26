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
    cancel_event: Event | None = None
) -> tuple[ChatCompletion, float, int] | None:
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
            response = await await_cancellable(
                lambda: model.generate(messages=messages, tools=tools), 
                cancel_event=cancel_event
            )
        except OperationCancelled:
            return None
        except Exception as error:
            elapsed_time = time.perf_counter() - start_time
            if on_event is not None:
                on_event(model_failed_event(
                    error=error,
                    run_id=run_id,
                    step=step,
                    elapsed_seconds=elapsed_time,
                    attempt=attempt
                ))
            if not (
                isinstance(error, ModelError)
                and error.retryable is True
                and attempt <= retry_policy.max_retries
            ):
                raise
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
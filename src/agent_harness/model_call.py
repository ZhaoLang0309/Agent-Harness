"""Perform one logical model step with bounded retries and attempt events."""

import time
from threading import Event

from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessageParam,
    ChatCompletionToolParam,
)

from agent_harness.event import (
    AgentEventHandler,
    ModelFailedEvent,
    ModelRequestEvent,
    ModelResponseEvent,
    ModelRetryEvent,
)
from agent_harness.providers.base import ChatModel, ModelError
from agent_harness.retry import RetryPolicy, retry_delay_seconds, wait_for_retry


def model_response_event(
    response: ChatCompletion,
    *,
    run_id: str,
    step: int,
    elapsed_seconds: float,
    attempt: int
) -> ModelResponseEvent:
    if response.usage is not None:
        prompt_tokens = response.usage.prompt_tokens
        completion_tokens = response.usage.completion_tokens
        total_tokens = response.usage.total_tokens
    else:
        prompt_tokens = completion_tokens = total_tokens = None
    return ModelResponseEvent(
        run_id=run_id,
        step=step,
        elapsed_seconds=elapsed_seconds,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        attempt=attempt
    )


def model_failed_event(
    error: Exception,
    *,
    run_id: str,
    step: int,
    elapsed_seconds: float,
    attempt: int
) -> ModelFailedEvent:
    if isinstance(error, ModelError):
        return ModelFailedEvent(
            run_id=run_id,
            step=step,
            elapsed_seconds=elapsed_seconds,
            category=error.category,
            retryable=error.retryable,
            message=str(error),
            status_code=error.status_code,
            attempt=attempt
        )
    return ModelFailedEvent(
        run_id=run_id,
        step=step,
        elapsed_seconds=elapsed_seconds,
        category="unknown",
        retryable=False,
        message="Model request failed unexpectedly.",
        status_code=None,
        attempt=attempt
    )


def generate_with_retries(
    *,
    model: ChatModel,
    messages: list[ChatCompletionMessageParam],
    tools: list[ChatCompletionToolParam],
    run_id: str,
    step: int,
    retry_policy: RetryPolicy,
    on_event: AgentEventHandler | None = None,
    cancel_event: Event | None = None
) -> tuple[ChatCompletion, float, int] | None:
    for attempt in range(1, retry_policy.max_retries + 2):
        if cancel_event is not None and cancel_event.is_set():
            return None
        if on_event is not None:
            on_event(ModelRequestEvent(run_id=run_id, step=step, attempt=attempt))
        if cancel_event is not None and cancel_event.is_set():
            return None
        start_time = time.perf_counter()
        try:
            response = model.generate(messages=messages, tools=tools)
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
            if not wait_for_retry(delay_seconds=delay, cancel_event=cancel_event):
                return None
            continue
        return response, time.perf_counter() - start_time, attempt

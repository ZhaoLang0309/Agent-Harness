"""Collect one owned stream before committing any response to runtime state."""

import asyncio
from threading import Event

from openai.types.chat import ChatCompletion, ChatCompletionMessageParam, ChatCompletionToolParam

from agent_harness.async_support import OperationCancelled
from agent_harness.providers.base import AsyncStreamingChatModel
from agent_harness.stream_assembly import StreamAccumulator
from agent_harness.stream_types import (
    ModelTextDelta,
    ModelTextDeltaHandler,
    StreamAttemptError,
    StreamObserverError,
)


async def collect_stream_response(
    *,
    model: AsyncStreamingChatModel,
    messages: list[ChatCompletionMessageParam],
    tools: list[ChatCompletionToolParam],
    run_id: str,
    step: int,
    attempt: int,
    cancel_event: Event,
    on_text_delta: ModelTextDeltaHandler | None = None,
) -> ChatCompletion:
    if cancel_event.is_set():
        raise OperationCancelled

    accumulator = StreamAccumulator()
    observer_error: Exception | None = None
    control_error: BaseException | None = None
    try:
        async with model.stream(messages=messages, tools=tools) as chunks:
            try:
                async for chunk in chunks:
                    if cancel_event.is_set():
                        raise OperationCancelled
                    text = accumulator.add_chunk(chunk)
                    if text is not None and on_text_delta is not None:
                        try:
                            on_text_delta(ModelTextDelta(
                                run_id=run_id, step=step, attempt=attempt, text=text,
                            ))
                        except Exception as error:
                            observer_error = error
                            raise StreamObserverError(error) from error
                    if cancel_event.is_set():
                        raise OperationCancelled
            except (OperationCancelled, asyncio.CancelledError) as error:
                control_error = error
                raise
        return accumulator.finish()
    except (OperationCancelled, asyncio.CancelledError, StreamObserverError):
        raise
    except Exception as error:
        # A failing __aexit__ must not turn cancellation or observer errors
        # into retryable model failures.
        current = asyncio.current_task()
        if current is not None and current.cancelling():
            raise asyncio.CancelledError from error
        if control_error is not None:
            raise control_error from error
        if observer_error is not None:
            raise StreamObserverError(observer_error) from error
        raise StreamAttemptError(error, has_payload=accumulator.has_payload) from error

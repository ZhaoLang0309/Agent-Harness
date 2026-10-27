"""Streaming presentation callbacks and internal failure-origin contracts."""

from collections.abc import Callable
from dataclasses import dataclass

from agent_harness.providers.base import AsyncChatModel, AsyncStreamingChatModel

@dataclass(frozen=True)
class ModelTextDelta:
    run_id: str
    step: int
    attempt: int
    text: str

type ModelTextDeltaHandler = Callable[[ModelTextDelta], None]

class StreamAttemptError(Exception):
    def __init__(self, original: Exception, *, has_payload: bool) -> None:
        super().__init__("Stream attempt failed.")
        self.original = original
        self.has_payload = has_payload

class StreamObserverError(Exception):
    def __init__(self, original: Exception) -> None:
        super().__init__("Stream observer failed.")
        self.original = original


def validate_stream_options(
    *,
    model: AsyncChatModel,
    stream: bool,
    on_text_delta: ModelTextDeltaHandler | None,
) -> AsyncStreamingChatModel | None:
    """Resolve optional streaming capability before request or context events."""
    if type(stream) is not bool:
        raise ValueError("stream must be a boolean.")
    if on_text_delta is not None and not callable(on_text_delta):
        raise ValueError("on_text_delta must be callable.")
    if not stream:
        if on_text_delta is not None:
            raise ValueError("on_text_delta requires stream=True.")
        return None
    if not isinstance(model, AsyncStreamingChatModel) or not callable(model.stream):
        raise ValueError("Streaming requires AsyncStreamingChatModel.")
    return model

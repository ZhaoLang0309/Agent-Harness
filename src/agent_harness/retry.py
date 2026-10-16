import time
from threading import Event
from typing import Annotated, Self
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from agent_harness.validation import require_positive_integer

type NonnegativeFiniteSeconds = Annotated[
    float,
    Field(strict=True, ge=0, allow_inf_nan=False)
]

_SECONDS = TypeAdapter(NonnegativeFiniteSeconds)

class RetryPolicy(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        validate_default=True
    )
    max_retries: Annotated[int, Field(strict=True, ge=0, le=10)] = 0
    base_delay_seconds: NonnegativeFiniteSeconds = 0.5
    max_delay_seconds: NonnegativeFiniteSeconds = 8.0

    @model_validator(mode="after")
    def check_delay_bounds(self) -> Self:
        if self.max_delay_seconds < self.base_delay_seconds:
            raise ValueError(
                "max_delay_seconds must be greater than or equal to "
                "base_delay_seconds"
            )
        return self

def retry_delay_seconds(
    *,
    retry_number: int,
    policy: RetryPolicy
) -> float:
    retry_number = require_positive_integer(value=retry_number, name="retry_number")
    delay = policy.base_delay_seconds
    if delay == 0:
        return 0.0

    for _ in range(retry_number - 1):
        if delay >= policy.max_delay_seconds:
            break
        delay = min(delay * 2, policy.max_delay_seconds)
    return delay

def wait_for_retry(
        *,
        delay_seconds: float,
        cancel_event: Event | None
) -> bool:
    delay_seconds = _SECONDS.validate_python(delay_seconds)
    if cancel_event is not None and cancel_event.is_set():
        return False
    deadline = time.monotonic() + delay_seconds
    while True:
        if cancel_event is not None and cancel_event.is_set():
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return True
        time.sleep(min(remaining, 0.1))
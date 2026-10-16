from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from openai.types.chat import ChatCompletion


type NonnegativeInteger = Annotated[
    int,
    Field(strict=True, ge=0),
]


class RunUsage(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        validate_default=True,
    )

    prompt_tokens: NonnegativeInteger = 0
    completion_tokens: NonnegativeInteger = 0
    total_tokens: NonnegativeInteger = 0
    reported_calls: NonnegativeInteger = 0
    missing_calls: NonnegativeInteger = 0


def accumulate_usage(usage: RunUsage, response: ChatCompletion) -> RunUsage:
    """Return a new snapshot, preserving unknown usage and reported zeroes."""
    totals = usage.model_dump()
    if response.usage is None:
        totals["missing_calls"] += 1
    else:
        totals["reported_calls"] += 1
        for name in ("prompt_tokens", "completion_tokens", "total_tokens"):
            totals[name] += getattr(response.usage, name)
    return RunUsage(**totals)

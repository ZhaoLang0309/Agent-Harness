from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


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
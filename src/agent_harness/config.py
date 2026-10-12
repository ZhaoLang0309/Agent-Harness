from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

PositiveInteger = Annotated[
    int,
    Field(strict=True, gt=0),
]

class RunLimits(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        validate_default=True
    )

    max_steps: PositiveInteger = 10
    max_tool_calls: PositiveInteger = 20
    max_history_turns: PositiveInteger | None = None
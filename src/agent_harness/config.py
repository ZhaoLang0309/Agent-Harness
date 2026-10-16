from pydantic import BaseModel, ConfigDict, Field

from agent_harness.validation import PositiveInteger
from agent_harness.retry import RetryPolicy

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
    retry: RetryPolicy = Field(default_factory=RetryPolicy)

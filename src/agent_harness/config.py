from pydantic import BaseModel, ConfigDict

from agent_harness.validation import PositiveInteger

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

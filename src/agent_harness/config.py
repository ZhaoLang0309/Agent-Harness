from pydantic import Field

from agent_harness.validation import FrozenModel, PositiveInteger
from agent_harness.retry import RetryPolicy

class RunLimits(FrozenModel):
    max_steps: PositiveInteger = 10
    max_tool_calls: PositiveInteger = 20
    max_history_turns: PositiveInteger | None = None
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    max_input_tokens: PositiveInteger | None = None

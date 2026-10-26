from pydantic import Field, model_validator
from typing import Self

from agent_harness.validation import FrozenModel, PositiveInteger
from agent_harness.retry import RetryPolicy
from agent_harness.compaction import CompactionPolicy

class RunLimits(FrozenModel):
    max_steps: PositiveInteger = 10
    max_tool_calls: PositiveInteger = 20
    max_history_turns: PositiveInteger | None = None
    retry: RetryPolicy = Field(default_factory=RetryPolicy)
    max_input_tokens: PositiveInteger | None = None
    compaction: CompactionPolicy = Field(default_factory=CompactionPolicy)

    @model_validator(mode="after")
    def check_compaction(self) -> Self:
        if self.compaction.mode == "drop_oldest_turns" and self.max_input_tokens is None:
            raise ValueError("max_input_tokens should not be None when compaction mode is not off.")
        return self

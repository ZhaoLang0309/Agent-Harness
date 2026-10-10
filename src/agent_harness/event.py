from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from agent_harness.schema import TerminationReason

@dataclass(frozen=True)
class ModelRequestEvent:
    run_id: str
    step: int
    kind: Literal["model_request"] = field(
        default="model_request",
        init=False
    )

@dataclass(frozen=True)
class ToolStartedEvent:
    run_id: str
    step: int
    call_id: str
    name: str
    kind: Literal["tool_started"] = field(
        default="tool_started",
        init=False
    )

@dataclass(frozen=True)
class ToolFinishedEvent:
    run_id: str
    step: int
    call_id: str
    name: str
    success: bool
    kind: Literal["tool_finished"] = field(
        default="tool_finished",
        init=False
    )

@dataclass(frozen=True)
class RunFinishedEvent:
    run_id: str
    model_calls: int
    termination_reason: TerminationReason
    kind: Literal["run_finished"] = field(
        default="run_finished",
        init=False
    )
    tool_calls: int = 0

type AgentEvent = (
    ModelRequestEvent
    | ToolStartedEvent
    | ToolFinishedEvent
    | RunFinishedEvent
)

type AgentEventHandler = Callable[[AgentEvent], None]
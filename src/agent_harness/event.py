from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from agent_harness.schema import TerminationReason, ToolRecoveryAction
from agent_harness.usage import RunUsage
from agent_harness.providers.base import ModelErrorCategory

@dataclass(frozen=True)
class ModelRequestEvent:
    run_id: str
    step: int
    kind: Literal["model_request"] = field(
        default="model_request",
        init=False
    )
    attempt: int = 1

@dataclass(frozen=True)
class ModelResponseEvent:
    run_id: str
    step: int
    elapsed_seconds: float
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    total_tokens: int | None = None
    kind: Literal["model_response"] = field(
        default="model_response",
        init=False
    )
    attempt: int = 1

@dataclass(frozen=True)
class ModelFailedEvent:
    run_id: str
    step: int
    elapsed_seconds: float
    category: ModelErrorCategory
    retryable: bool
    message: str
    status_code: int | None = None
    kind: Literal["model_failed"] = field(
        default="model_failed",
        init=False
    )
    attempt: int = 1

@dataclass(frozen=True)
class ModelRetryEvent:
    run_id: str
    step: int
    attempt: int
    delay_seconds: float
    kind: Literal["model_retry"] = field(
        default="model_retry",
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
class ToolRecoveryEvent:
    run_id: str
    step: int
    call_id: str
    name: str
    error_code: str
    action: ToolRecoveryAction
    recoveries_used: int
    kind: Literal["tool_recovery"] = field(default="tool_recovery", init=False)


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
    usage: RunUsage | None = None

@dataclass(frozen=True)
class ContextEstimatedEvent:
    run_id: str
    step: int
    estimated_input_tokens: int
    method: str
    max_input_tokens: int | None
    kind: Literal["context_estimated"] = field(
        default="context_estimated",
        init=False
    )

@dataclass(frozen=True)
class ContextCompactedEvent:
    run_id: str
    step: int
    removed_turns: int
    estimated_input_tokens_before: int
    estimated_input_tokens_after: int
    method: str
    kind: Literal["context_compacted"] = field(
        default="context_compacted",
        init=False
    )

type AgentEvent = (
    ModelRequestEvent
    | ModelResponseEvent
    | ModelFailedEvent
    | ModelRetryEvent
    | ToolStartedEvent
    | ToolFinishedEvent
    | ToolRecoveryEvent
    | RunFinishedEvent
    | ContextEstimatedEvent
    | ContextCompactedEvent
)

type AgentEventHandler = Callable[[AgentEvent], None]

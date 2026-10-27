"""Bound model-directed repairs without automatically retrying tool execution."""

import json
from dataclasses import dataclass, field
from typing import Literal

from agent_harness.event import AgentEventHandler, ToolRecoveryEvent
from agent_harness.schema import ToolRecoveryStopReason, ToolRecoveryAction
from agent_harness.tool_registry import ToolArguments, ToolDefinition
from agent_harness.validation import FrozenModel, NonnegativeInteger


class ToolRecoveryPolicy(FrozenModel):
    max_recoveries: NonnegativeInteger = 2


@dataclass(frozen=True)
class RecoveryDecision:
    error_code: str
    action: ToolRecoveryAction
    recoveries_used: int


@dataclass
class ToolRecoveryState:
    """Mutable ledger owned by one invocation, never shared through configuration."""

    policy: ToolRecoveryPolicy
    recoveries_used: int = 0
    stop_reason: ToolRecoveryStopReason | None = None
    decision: RecoveryDecision | None = None
    _successful_actions: set[tuple[str, str]] = field(default_factory=set, init=False, repr=False)
    _current_action: tuple[str, str] | None = field(default=None, init=False, repr=False)

    def begin_attempt(self) -> None:
        self.decision = None
        self._current_action = None

    @staticmethod
    def _key(tool: ToolDefinition, arguments: ToolArguments) -> tuple[str, str]:
        return tool.name, json.dumps(
            arguments.model_dump(mode="json"), sort_keys=True,
            ensure_ascii=False, separators=(",", ":"), allow_nan=False,
        )

    def blocks_replay(self, tool: ToolDefinition, arguments: ToolArguments) -> bool:
        # Capture before handler entry: handlers may mutate their argument model.
        self._current_action = None if tool.retry_safe else self._key(tool, arguments)
        if self._current_action is None or self._current_action not in self._successful_actions:
            return False
        self.stop_reason = "tool_recovery_stopped"
        self.decision = RecoveryDecision("tool_replay_blocked", "replay_blocked", self.recoveries_used)
        return True

    def record_success(self) -> None:
        if self._current_action is not None:
            self._successful_actions.add(self._current_action)

    def record_failure(self, code: str, *, execution_started: bool, retry_safe: bool = False) -> None:
        action: Literal["repair", "stop"]
        repairable = (
            retry_safe if execution_started else code in {"invalid_arguments", "unknown_tool"}
        )
        if code in {"tool_denied", "permission_denied", "cancelled", "async_tool_required"}:
            repairable = False
        if not repairable:
            self.stop_reason = "tool_recovery_stopped"
            action = "stop"
        elif self.recoveries_used >= self.policy.max_recoveries:
            self.stop_reason = "tool_recovery_exhausted"
            action = "stop"
        else:
            self.recoveries_used += 1
            action = "repair"
        self.decision = RecoveryDecision(code, action, self.recoveries_used)

    def emit_decision(
        self, *, on_event: AgentEventHandler | None, run_id: str, step: int, call_id: str, name: str,
    ) -> None:
        if on_event is not None and self.decision is not None:
            on_event(ToolRecoveryEvent(
                run_id=run_id, step=step, call_id=call_id, name=name,
                error_code=self.decision.error_code, action=self.decision.action,
                recoveries_used=self.decision.recoveries_used,
            ))


def create_recovery_state(policy: ToolRecoveryPolicy | None) -> ToolRecoveryState | None:
    if policy is None:
        return None
    if not isinstance(policy, ToolRecoveryPolicy):
        raise TypeError("tool_recovery_policy must be ToolRecoveryPolicy or None.")
    return ToolRecoveryState(policy)

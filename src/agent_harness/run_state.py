"""Run outcomes and the mutable state owned by one runtime invocation."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import uuid4

from openai.types.chat import ChatCompletion, ChatCompletionMessageParam

from agent_harness.dispatch import tool_error
from agent_harness.event import AgentEventHandler, RunFinishedEvent
from agent_harness.schema import TerminationReason, ToolRecoveryStopReason
from agent_harness.usage import RunUsage, accumulate_usage


@dataclass
class AgentRun:
    answer: str | None
    termination_reason: TerminationReason
    model_calls: int
    messages: list[ChatCompletionMessageParam]
    tool_calls: int = 0
    usage: RunUsage | None = None


@dataclass
class RunState:
    """Keep counters, history, and normal termination snapshots in one place."""

    messages: list[ChatCompletionMessageParam]
    on_event: AgentEventHandler | None = None
    run_id: str = field(default_factory=lambda: uuid4().hex)
    model_calls: int = 0
    tool_calls: int = 0
    usage: RunUsage = field(default_factory=RunUsage)

    def record_response(self, response: ChatCompletion) -> None:
        self.model_calls += 1
        self.usage = accumulate_usage(self.usage, response)

    def finish(
        self,
        reason: TerminationReason,
        *,
        answer: str | None = None,
    ) -> AgentRun:
        result = AgentRun(
            answer=answer,
            termination_reason=reason,
            model_calls=self.model_calls,
            messages=self.messages,
            tool_calls=self.tool_calls,
            usage=self.usage,
        )
        if self.on_event is not None:
            self.on_event(RunFinishedEvent(
                run_id=self.run_id,
                model_calls=result.model_calls,
                termination_reason=result.termination_reason,
                tool_calls=result.tool_calls,
                usage=result.usage,
            ))
        return result

    def cancel(self, pending_call_ids: Iterable[str] = ()) -> AgentRun:
        for call_id in pending_call_ids:
            self.messages.append(tool_error(
                call_id=call_id,
                code="cancelled",
                message="Agent run cancelled before this tool call.",
            ))
        return self.finish("cancelled")

    def invalidate_context(self, pending_call_ids: Iterable[str]) -> AgentRun:
        for call_id in pending_call_ids:
            self.messages.append(tool_error(
                call_id=call_id, code="context_invalidated",
                message="Context changed before this tool call was attempted.",
            ))
        return self.finish("context_invalidated")

    def stop_tool_recovery(self, reason: ToolRecoveryStopReason, pending_call_ids: Iterable[str]) -> AgentRun:
        for call_id in pending_call_ids:
            self.messages.append(tool_error(
                call_id=call_id, code="tool_recovery_skipped",
                message="Tool recovery stopped this batch before this call was attempted.",
            ))
        return self.finish(reason)

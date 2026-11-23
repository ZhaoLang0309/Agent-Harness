"""Shared per-run transitions; sync and async drivers own only blocking/awaiting I/O."""

import json
from collections.abc import Callable, Sequence
from dataclasses import replace
from threading import Event
from typing import cast

from openai.types.chat import (
    ChatCompletion, ChatCompletionMessageFunctionToolCall, ChatCompletionMessageParam, ChatCompletionToolMessageParam,
)

from agent_harness.config import RunLimits
from agent_harness.context import ContextEstimator, JsonHeuristicEstimator
from agent_harness.references import ReferenceEstimator, RequestProjection, with_reference
from agent_harness.context_preparation import prepare_context
from agent_harness.dispatch import tool_error
from agent_harness.event import AgentEventHandler, ToolFinishedEvent, ToolStartedEvent
from agent_harness.history import assistant_message_to_history, prepare_messages
from agent_harness.model_call import model_response_event
from agent_harness.run_state import AgentRun, RunState
from agent_harness.tool_recovery import ToolRecoveryState
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.validation import require_nonblank_string


type ModelResult = tuple[ChatCompletion, float, int] | None
type ToolBatch = list[ChatCompletionMessageFunctionToolCall]


class RunController:
    """Own one invocation's decisions and snapshots, never a model/client lifetime."""

    def __init__(
        self, *, user_input: str, system_prompt: str, context: ToolContext,
        tool_registry: ToolRegistry, limits: RunLimits, on_event: AgentEventHandler | None,
        previous_run: AgentRun | None, cancel_event: Event | None,
        context_estimator: ContextEstimator | None, recovery: ToolRecoveryState | None,
        reference_text: str | None = None,
        capture_projection: Callable[[], RequestProjection] | None = None,
        context_valid: Callable[[], bool] | None = None,
    ) -> None:
        system_prompt = require_nonblank_string(system_prompt, name="system_prompt")
        user_input = require_nonblank_string(user_input, name="user_input")
        self.context = replace(context, cancel_event=cancel_event)
        self.registry = tool_registry.snapshot()
        self.tools = self.registry.api_tools()
        self.limits = limits
        self.on_event = on_event
        self.cancel_event = cancel_event
        self.reference_text = (require_nonblank_string(reference_text, name="reference_text")
                               if reference_text is not None else None)
        self.estimator = context_estimator
        self.capture_projection = capture_projection
        self.context_valid = context_valid
        self.project: RequestProjection = self._static_projection
        self.recovery = recovery
        self.state = RunState(
            messages=prepare_messages(
                user_input=user_input, system_prompt=system_prompt, previous_run=previous_run,
                max_history_turns=limits.max_history_turns,
            ),
            on_event=on_event,
        )

    def _static_projection(self, messages: list[ChatCompletionMessageParam]) -> list[ChatCompletionMessageParam]:
        return with_reference(messages, self.reference_text)

    @property
    def request_messages(self) -> list[ChatCompletionMessageParam]:
        return self.project(self.state.messages)

    @property
    def cancelled(self) -> bool:
        return self.cancel_event is not None and self.cancel_event.is_set()

    def _check_context(self, pending: Sequence[ChatCompletionMessageFunctionToolCall] = ()) -> AgentRun | None:
        if self.context_valid is not None and not self.context_valid():
            return self.state.invalidate_context(call.id for call in pending)
        return None

    def prepare_step(self) -> AgentRun | None:
        if self.cancelled:
            return self.state.cancel()
        invalid = self._check_context()
        if invalid is not None:
            return invalid
        if self.capture_projection is not None:
            self.project = self.capture_projection()
        estimator = self.estimator
        if ((self.capture_projection is not None or self.reference_text is not None)
                and (estimator is not None or self.limits.max_input_tokens is not None)):
            estimator = ReferenceEstimator(estimator or JsonHeuristicEstimator(), self.project)
        stop = prepare_context(
            state=self.state, tools=self.tools, limits=self.limits,
            estimator=estimator, cancel_event=self.cancel_event,
        )
        if stop == "cancelled":
            return self.state.cancel()
        if stop is not None:
            return self.state.finish(stop)
        return self._check_context()

    def accept_response(self, result: ModelResult) -> AgentRun | ToolBatch:
        if result is None:
            return self.state.cancel()
        response, elapsed_seconds, attempt = result
        self.state.record_response(response)
        if self.on_event is not None:
            self.on_event(model_response_event(
                response=response, run_id=self.state.run_id, step=self.state.model_calls,
                elapsed_seconds=elapsed_seconds, attempt=attempt,
            ))
        choice = response.choices[0]
        message = choice.message
        self.state.messages.append(assistant_message_to_history(message))
        is_tool_response = choice.finish_reason == "tool_calls" and bool(message.tool_calls)
        is_final = choice.finish_reason == "stop" and not message.tool_calls and message.content is not None
        # Preserve incomplete-response precedence over observer-requested cancellation.
        if not (is_tool_response or is_final):
            return self.state.finish("model_incomplete")
        if self.cancelled:
            return self.state.cancel(call.id for call in message.tool_calls or ())
        invalid = self._check_context(cast(ToolBatch, message.tool_calls or []))
        if invalid is not None:
            return invalid
        if is_final:
            return self.state.finish("completed", answer=message.content)
        calls = cast(ToolBatch, message.tool_calls)
        remaining = self.limits.max_tool_calls - self.state.tool_calls
        if len(calls) > remaining:
            for call in calls:
                self.state.messages.append(tool_error(
                    call_id=call.id, code="tool_budget_exceeded",
                    message=(f"Requested {len(calls)} tool calls, but only {remaining} remain. "
                             "No tools in this batch were executed."),
                ))
            return self.state.finish("tool_budget_exceeded")
        return calls

    def begin_tool(
        self, call: ChatCompletionMessageFunctionToolCall, pending: Sequence[ChatCompletionMessageFunctionToolCall],
    ) -> AgentRun | None:
        if self.cancelled:
            return self.state.cancel(item.id for item in pending)
        invalid = self._check_context(pending)
        if invalid is not None:
            return invalid
        self.state.tool_calls += 1
        if self.on_event is not None:
            self.on_event(ToolStartedEvent(
                run_id=self.state.run_id, step=self.state.model_calls,
                call_id=call.id, name=call.function.name,
            ))
        return None

    def finish_tool(
        self, call: ChatCompletionMessageFunctionToolCall, feedback: ChatCompletionToolMessageParam,
        pending: Sequence[ChatCompletionMessageFunctionToolCall],
    ) -> AgentRun | None:
        self.state.messages.append(feedback)
        if self.on_event is not None:
            payload = json.loads(feedback["content"])
            self.on_event(ToolFinishedEvent(
                run_id=self.state.run_id, step=self.state.model_calls,
                call_id=call.id, name=call.function.name, success=payload.get("success"),
            ))
        if self.cancelled and self.context_valid is not None:
            return self.state.cancel(item.id for item in pending)
        invalid = self._check_context(pending)
        if invalid is not None:
            return invalid
        if self.recovery is not None:
            self.recovery.emit_decision(
                on_event=self.on_event, run_id=self.state.run_id, step=self.state.model_calls,
                call_id=call.id, name=call.function.name,
            )
            if self.cancelled:
                return self.state.cancel(item.id for item in pending)
            if self.recovery.stop_reason is not None:
                return self.state.stop_tool_recovery(self.recovery.stop_reason, (item.id for item in pending))
        return None

    def finish_batch(self) -> AgentRun | None:
        return self.state.cancel() if self.cancelled else None

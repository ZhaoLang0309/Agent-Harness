"""Orchestrate model steps and tool batches within caller-supplied limits."""

import json
from dataclasses import replace
from threading import Event

from agent_harness.config import RunLimits
from agent_harness.dispatch import execute_tool_call, tool_error
from agent_harness.event import (
    AgentEventHandler, 
    ToolFinishedEvent, 
    ToolStartedEvent, 
    ContextEstimatedEvent,
    ContextCompactedEvent
)
from agent_harness.history import assistant_message_to_history, prepare_messages
from agent_harness.model_call import generate_with_retries, model_response_event
from agent_harness.providers.base import ChatModel
from agent_harness.run_state import AgentRun, RunState
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.validation import require_nonblank_string
from agent_harness.permissions import ToolPermissionPolicy
from agent_harness.context import (
    JsonHeuristicEstimator,
    ContextEstimator,
    is_context_over_limit,
    estimate_context
)
from agent_harness.compaction import CompactionPolicy, compact_old_turns


def run_agent(
    *,
    user_input: str,
    model: ChatModel,
    context: ToolContext,
    system_prompt: str,
    tool_registry: ToolRegistry,
    limits: RunLimits,
    on_event: AgentEventHandler | None = None,
    previous_run: AgentRun | None = None,
    cancel_event: Event | None = None,
    permission_policy: ToolPermissionPolicy | None = None,
    context_estimator: ContextEstimator | None = None,
) -> AgentRun:
    execution_context = replace(context, cancel_event=cancel_event)
    system_prompt = require_nonblank_string(system_prompt, name="system_prompt")
    user_input = require_nonblank_string(user_input, name="user_input")
    tools = tool_registry.api_tools()
    state = RunState(
        messages=prepare_messages(
            user_input=user_input,
            system_prompt=system_prompt,
            previous_run=previous_run,
            max_history_turns=limits.max_history_turns,
        ),
        on_event=on_event,
    )

    for _ in range(limits.max_steps):

        if cancel_event is not None and cancel_event.is_set():
            return state.cancel()

        if limits.max_input_tokens is None:
            if context_estimator is not None:
                estimate = estimate_context(
                    estimator=context_estimator,
                    messages=state.messages,
                    tools=tools,
                )
                if cancel_event is not None and cancel_event.is_set():
                    return state.cancel()
                if on_event is not None:
                    on_event(
                        ContextEstimatedEvent(
                            run_id=state.run_id,
                            step=state.model_calls+1,
                            estimated_input_tokens=estimate.estimated_input_tokens,
                            method=estimate.method,
                            max_input_tokens=limits.max_input_tokens
                        )
                    )
                if cancel_event is not None and cancel_event.is_set():
                    return state.cancel()
        else:
            estimator = (
                        JsonHeuristicEstimator() if context_estimator is None
                        else context_estimator
                    )
            estimate = estimate_context(
                    estimator=estimator,
                    messages=state.messages,
                    tools=tools,
                )
            if cancel_event is not None and cancel_event.is_set():
                return state.cancel()
            if on_event is not None:
                on_event(
                    ContextEstimatedEvent(
                        run_id=state.run_id,
                        step=state.model_calls+1,
                        estimated_input_tokens=estimate.estimated_input_tokens,
                        method=estimate.method,
                        max_input_tokens=limits.max_input_tokens
                    )
                )
            if cancel_event is not None and cancel_event.is_set():
                return state.cancel()
            if is_context_over_limit(
                estimate=estimate,
                max_input_tokens=limits.max_input_tokens
            ):
                if limits.compaction.mode == "off":
                    return state.finish("context_limit_exceeded")
                else:
                    compact_result = compact_old_turns(
                        messages=state.messages,
                        tools=tools,
                        estimator=estimator,
                        initial_estimate=estimate,
                        max_input_tokens=limits.max_input_tokens,
                        keep_recent_completed_turns=limits.compaction.keep_recent_completed_turns,
                        cancel_event=cancel_event
                    )
                    if compact_result is None:
                        return state.cancel()
                    elif compact_result.removed_turns == 0:
                        return state.finish("context_limit_exceeded")
                    else:
                        if cancel_event is not None and cancel_event.is_set():
                            return state.cancel()
                        state.messages = compact_result.messages
                        if on_event is not None:
                            on_event(
                                ContextCompactedEvent(
                                    run_id=state.run_id,
                                    step=state.model_calls+1,
                                    removed_turns=compact_result.removed_turns,
                                    estimated_input_tokens_before=estimate.estimated_input_tokens,
                                    estimated_input_tokens_after=compact_result.estimate.estimated_input_tokens,
                                    method=compact_result.estimate.method,
                                )
                            )

        result = generate_with_retries(
            model=model,
            messages=state.messages,
            tools=tools,
            run_id=state.run_id,
            step=state.model_calls + 1,
            retry_policy=limits.retry,
            on_event=on_event,
            cancel_event=cancel_event,
        )
        if result is None:
            return state.cancel()

        response, elapsed_seconds, attempt = result
        state.record_response(response)
        if on_event is not None:
            on_event(model_response_event(
                response=response,
                run_id=state.run_id,
                step=state.model_calls,
                elapsed_seconds=elapsed_seconds,
                attempt=attempt,
            ))
        choice = response.choices[0]
        assistant_message = choice.message
        state.messages.append(assistant_message_to_history(assistant_message))
        is_tool_response = (
            choice.finish_reason == "tool_calls" and bool(assistant_message.tool_calls)
        )
        is_final_response = (
            choice.finish_reason == "stop"
            and not assistant_message.tool_calls
            and assistant_message.content is not None
        )

        # Incomplete responses take precedence over callback-requested cancellation.
        if not (is_tool_response or is_final_response):
            return state.finish("model_incomplete")
        if cancel_event is not None and cancel_event.is_set():
            return state.cancel(
                [call.id for call in assistant_message.tool_calls] if is_tool_response else ()
            )
        if is_final_response:
            return state.finish("completed", answer=assistant_message.content)

        remaining = limits.max_tool_calls - state.tool_calls
        requested = len(assistant_message.tool_calls)
        if requested > remaining:
            for call in assistant_message.tool_calls:
                state.messages.append(tool_error(
                    call_id=call.id,
                    code="tool_budget_exceeded",
                    message=(
                        f"Requested {requested} tool calls, but only {remaining} remain. "
                        "No tools in this batch were executed."
                    ),
                ))
            return state.finish("tool_budget_exceeded")

        for index, call in enumerate(assistant_message.tool_calls):
            if cancel_event is not None and cancel_event.is_set():
                return state.cancel(
                    pending.id for pending in assistant_message.tool_calls[index:]
                )
            state.tool_calls += 1
            if on_event is not None:
                on_event(ToolStartedEvent(
                    run_id=state.run_id,
                    step=state.model_calls,
                    call_id=call.id,
                    name=call.function.name,
                ))
            tool_message = execute_tool_call(
                call_id=call.id,
                name=call.function.name,
                arguments_json=call.function.arguments,
                context=execution_context,
                tool_registry=tool_registry,
                permission_policy=permission_policy
            )
            state.messages.append(tool_message)
            if on_event is not None:
                payload = json.loads(tool_message.get("content"))
                on_event(ToolFinishedEvent(
                    run_id=state.run_id,
                    step=state.model_calls,
                    call_id=call.id,
                    name=call.function.name,
                    success=payload.get("success"),
                ))
        if cancel_event is not None and cancel_event.is_set():
            return state.cancel()

    return state.finish("max_steps_exceeded")

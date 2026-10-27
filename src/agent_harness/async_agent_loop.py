"""Orchestrate model steps and tool batches within caller-supplied limits."""

import asyncio
import json
from dataclasses import replace
from threading import Event

from agent_harness.config import RunLimits
from agent_harness.dispatch import tool_error
from agent_harness.async_dispatch import execute_tool_call_async
from agent_harness.event import (
    AgentEventHandler,
    ToolFinishedEvent,
    ToolStartedEvent,
)
from agent_harness.history import assistant_message_to_history, prepare_messages
from agent_harness.model_call import model_response_event
from agent_harness.async_model_call import generate_with_retries_async
from agent_harness.providers.base import AsyncChatModel
from agent_harness.run_state import AgentRun, RunState
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.validation import require_nonblank_string
from agent_harness.permissions import ToolPermissionPolicy
from agent_harness.context import ContextEstimator
from agent_harness.context_preparation import prepare_context
from agent_harness.stream_types import ModelTextDeltaHandler, validate_stream_options
from agent_harness.tool_recovery import ToolRecoveryPolicy, create_recovery_state


async def run_agent_async(
    *,
    user_input: str,
    model: AsyncChatModel,
    context: ToolContext,
    system_prompt: str,
    tool_registry: ToolRegistry,
    limits: RunLimits,
    on_event: AgentEventHandler | None = None,
    previous_run: AgentRun | None = None,
    cancel_event: Event | None = None,
    permission_policy: ToolPermissionPolicy | None = None,
    context_estimator: ContextEstimator | None = None,
    stream: bool = False,
    on_text_delta: ModelTextDeltaHandler | None = None,
    tool_recovery_policy: ToolRecoveryPolicy | None = None,
) -> AgentRun:
    recovery = create_recovery_state(tool_recovery_policy)
    validate_stream_options(model=model, stream=stream, on_text_delta=on_text_delta)
    cancel_event = (
        cancel_event
        if cancel_event is not None
        else Event()
    )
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
    try:
        for _ in range(limits.max_steps):
            context_stop = prepare_context(
                state=state,
                tools=tools,
                limits=limits,
                estimator=context_estimator,
                cancel_event=cancel_event,
            )
            if context_stop == "cancelled":
                return state.cancel()
            if context_stop is not None:
                return state.finish(context_stop)

            result = await generate_with_retries_async(
                model=model,
                messages=state.messages,
                tools=tools,
                run_id=state.run_id,
                step=state.model_calls + 1,
                retry_policy=limits.retry,
                on_event=on_event,
                cancel_event=cancel_event,
                stream=stream,
                on_text_delta=on_text_delta,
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
                tool_message = await execute_tool_call_async(
                    call_id=call.id,
                    name=call.function.name,
                    arguments_json=call.function.arguments,
                    context=execution_context,
                    tool_registry=tool_registry,
                    permission_policy=permission_policy,
                    recovery_state=recovery,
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
                if recovery is not None:
                    recovery.emit_decision(
                        on_event=on_event, run_id=state.run_id, step=state.model_calls,
                        call_id=call.id, name=call.function.name,
                    )
                    if cancel_event.is_set():
                        return state.cancel(pending.id for pending in assistant_message.tool_calls[index + 1:])
                    if recovery.stop_reason is not None:
                        return state.stop_tool_recovery(
                            recovery.stop_reason,
                            (pending.id for pending in assistant_message.tool_calls[index + 1:]),
                        )
            if cancel_event is not None and cancel_event.is_set():
                return state.cancel()

        return state.finish("max_steps_exceeded")
    
    except asyncio.CancelledError:
        cancel_event.set()
        raise
    

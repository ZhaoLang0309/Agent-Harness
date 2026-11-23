"""Async I/O driver with run-owned cancellation and shared runtime transitions."""

import asyncio
from collections.abc import Callable
from threading import Event

from agent_harness.async_dispatch import execute_tool_call_async
from agent_harness.async_model_call import generate_with_retries_async
from agent_harness.config import RunLimits
from agent_harness.context import ContextEstimator
from agent_harness.event import AgentEventHandler
from agent_harness.permissions import ToolPermissionPolicy
from agent_harness.providers.base import AsyncChatModel
from agent_harness.references import RequestProjection
from agent_harness.run_state import AgentRun
from agent_harness.runtime_controller import RunController
from agent_harness.stream_types import ModelTextDeltaHandler, validate_stream_options
from agent_harness.tool_recovery import ToolRecoveryPolicy, create_recovery_state
from agent_harness.tool_registry import ToolContext, ToolRegistry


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
    reference_text: str | None = None,
    capture_projection: Callable[[], RequestProjection] | None = None,
    context_valid: Callable[[], bool] | None = None,
) -> AgentRun:
    recovery = create_recovery_state(tool_recovery_policy)
    validate_stream_options(model=model, stream=stream, on_text_delta=on_text_delta)
    cancel_event = cancel_event if cancel_event is not None else Event()
    controller = RunController(
        user_input=user_input, system_prompt=system_prompt, context=context,
        tool_registry=tool_registry, limits=limits, on_event=on_event,
        previous_run=previous_run, cancel_event=cancel_event,
        context_estimator=context_estimator, recovery=recovery,
        reference_text=reference_text, capture_projection=capture_projection,
        context_valid=context_valid,
    )
    state = controller.state
    try:
        for _ in range(limits.max_steps):
            stopped = controller.prepare_step()
            if stopped is not None:
                return stopped
            result = await generate_with_retries_async(
                model=model, messages=controller.request_messages, tools=controller.tools,
                run_id=state.run_id, step=state.model_calls + 1,
                retry_policy=limits.retry, on_event=on_event, cancel_event=cancel_event,
                stream=stream, on_text_delta=on_text_delta,
            )
            batch = controller.accept_response(result)
            if isinstance(batch, AgentRun):
                return batch
            for index, call in enumerate(batch):
                stopped = controller.begin_tool(call, batch[index:])
                if stopped is not None:
                    return stopped
                feedback = await execute_tool_call_async(
                    call_id=call.id, name=call.function.name, arguments_json=call.function.arguments,
                    context=controller.context, tool_registry=controller.registry,
                    permission_policy=permission_policy, recovery_state=recovery,
                )
                stopped = controller.finish_tool(call, feedback, batch[index + 1:])
                if stopped is not None:
                    return stopped
            stopped = controller.finish_batch()
            if stopped is not None:
                return stopped
        return state.finish("max_steps_exceeded")
    except asyncio.CancelledError:
        cancel_event.set()
        raise
    

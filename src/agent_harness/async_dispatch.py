import asyncio
from dataclasses import replace
from threading import Event
from typing import cast

from openai.types.chat import ChatCompletionToolMessageParam

from agent_harness.async_support import OperationCancelled, await_cancellable, run_sync_owned
from agent_harness.dispatch import (
    EXPECTED_TOOL_ERRORS, PreparedToolCall, execute_tool_call, prepare_tool_call,
    tool_error, tool_exception_feedback, tool_success,
    record_tool_feedback, replay_feedback,
)
from agent_harness.permissions import ToolPermissionPolicy
from agent_harness.tool_registry import AsyncToolHandler, ToolContext, ToolRegistry
from agent_harness.tool_recovery import ToolRecoveryState


async def execute_tool_call_async(
    *,
    call_id: str,
    name: str,
    arguments_json: str,
    context: ToolContext,
    tool_registry: ToolRegistry,
    permission_policy: ToolPermissionPolicy | None = None,
    recovery_state: ToolRecoveryState | None = None,
) -> ChatCompletionToolMessageParam:
    if recovery_state is not None:
        recovery_state.begin_attempt()
    cancel_event = (
        context.cancel_event
        if context.cancel_event is not None
        else Event()
    )
    execution_context = replace(context, cancel_event=cancel_event)

    try:
        try:
            native = isinstance(name, str) and tool_registry.get(name).is_async
        except KeyError:
            native = False
        if native:
            prepared = await run_sync_owned(
                lambda: prepare_tool_call(
                    call_id=call_id, name=name, arguments_json=arguments_json,
                    context=execution_context, tool_registry=tool_registry,
                    permission_policy=permission_policy,
                ),
                cancel_event=cancel_event,
            )
            if not isinstance(prepared, PreparedToolCall):
                return record_tool_feedback(prepared, recovery_state)
            blocked = replay_feedback(call_id, prepared, recovery_state)
            if blocked is not None:
                return blocked
            try:
                output = await await_cancellable(
                    lambda: cast(AsyncToolHandler, prepared.tool.handler)(execution_context, prepared.arguments),
                    cancel_event=cancel_event,
                )
            except EXPECTED_TOOL_ERRORS as error:
                return record_tool_feedback(tool_exception_feedback(call_id, error), recovery_state, prepared=prepared)
            return record_tool_feedback(tool_success(call_id, output), recovery_state, prepared=prepared)
        return await run_sync_owned(
            lambda: execute_tool_call(
                call_id=call_id,
                name=name,
                arguments_json=arguments_json,
                context=execution_context,
                tool_registry=tool_registry,
                permission_policy=permission_policy,
                recovery_state=recovery_state,
            ),
            cancel_event=cancel_event,
        )
    except OperationCancelled:
        return tool_error(
            call_id=call_id,
            code="cancelled",
            message="Agent run cancelled before this tool call.",
        )
    except asyncio.CancelledError:
        cancel_event.set()
        raise

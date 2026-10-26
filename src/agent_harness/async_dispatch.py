from dataclasses import replace
from threading import Event

from openai.types.chat import ChatCompletionToolMessageParam

from agent_harness.async_support import OperationCancelled, run_sync_owned
from agent_harness.dispatch import execute_tool_call, tool_error
from agent_harness.permissions import ToolPermissionPolicy
from agent_harness.tool_registry import ToolContext, ToolRegistry


async def execute_tool_call_async(
    *,
    call_id: str,
    name: str,
    arguments_json: str,
    context: ToolContext,
    tool_registry: ToolRegistry,
    permission_policy: ToolPermissionPolicy | None = None,
) -> ChatCompletionToolMessageParam:
    cancel_event = (
        context.cancel_event
        if context.cancel_event is not None
        else Event()
    )
    execution_context = replace(context, cancel_event=cancel_event)

    try:
        return await run_sync_owned(
            lambda: execute_tool_call(
                call_id=call_id,
                name=name,
                arguments_json=arguments_json,
                context=execution_context,
                tool_registry=tool_registry,
                permission_policy=permission_policy,
            ),
            cancel_event=cancel_event,
        )
    except OperationCancelled:
        return tool_error(
            call_id=call_id,
            code="cancelled",
            message="Agent run cancelled before this tool call.",
        )
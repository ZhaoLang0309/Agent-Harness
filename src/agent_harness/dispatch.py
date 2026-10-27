"""Validate and execute one tool call, returning correlated model feedback."""

import json
from subprocess import TimeoutExpired
from copy import deepcopy
from dataclasses import dataclass
from typing import cast

from openai.types.chat import ChatCompletionToolMessageParam
from pydantic import ValidationError

from agent_harness.error import WorkspaceConflictError, ToolExecutionError
from agent_harness.schema import ToolResult, ToolOutput
from agent_harness.tool_registry import ToolContext, ToolRegistry, ToolArguments, ToolDefinition, SyncToolHandler
from agent_harness.validation import parse_json_object, require_nonblank_string
from agent_harness.permissions import ToolPermissionPolicy, ToolPermissionRequest, PermissionDecision
from agent_harness.tool_recovery import ToolRecoveryState


def _tool_message(
    call_id: str,
    payload: ToolResult,
) -> ChatCompletionToolMessageParam:
    return {
        "role": "tool",
        "tool_call_id": call_id,
        "content": json.dumps(
            payload,
            ensure_ascii=False,
            allow_nan=False,
        ),
    }


def tool_error(
    call_id: str,
    code: str,
    message: str,
) -> ChatCompletionToolMessageParam:
    return _tool_message(
        call_id=call_id,
        payload={
            "success": False,
            "error": {
                "code": code,
                "message": message
            }
        }
    )

def _permission_feedback(
        *,
        call_id: str,
        name: str,
        arguments: ToolArguments,
        context: ToolContext,
        permission_policy: ToolPermissionPolicy | None
) -> ChatCompletionToolMessageParam | None:
    if permission_policy is None:
        return None
    if context.cancel_event is not None and context.cancel_event.is_set():
        return tool_error(
            call_id=call_id,
            code="cancelled",
            message="Agent run cancelled before this tool call."
        )
    arguments_dict = deepcopy(arguments.model_dump(mode="json"))
    decision =  permission_policy(ToolPermissionRequest(
        call_id=call_id,
        name=name,
        arguments=arguments_dict,
        workspace=context.workspace,
        cancel_event=context.cancel_event
    ))
    if not isinstance(decision, PermissionDecision):
        raise TypeError("Permission policy must return PermissionDecision.")
    if context.cancel_event is not None and context.cancel_event.is_set():
        return tool_error(
            call_id=call_id,
            code="cancelled",
            message="Agent run cancelled before this tool call."
        )
    if not decision.allowed:
        return tool_error(
            call_id=call_id,
            code="tool_denied",
            message=decision.reason
        )
    return None

@dataclass(frozen=True)
class PreparedToolCall:
    tool: ToolDefinition
    arguments: ToolArguments


def prepare_tool_call(
    *,
    call_id: str,
    name: str,
    arguments_json: str,
    context: ToolContext,
    tool_registry: ToolRegistry,
    permission_policy: ToolPermissionPolicy | None = None
) -> PreparedToolCall | ChatCompletionToolMessageParam:
    call_id = require_nonblank_string(call_id, name="call_id")

    try:
        name = require_nonblank_string(name, name="Tool name")
    except ValueError as error:
        return tool_error(
            call_id=call_id,
            code="unknown_tool",
            message=str(error),
        )

    try:
        arguments = parse_json_object(arguments_json)
    except json.JSONDecodeError as error:
        return tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message=f"Invalid JSON: {error.msg}.",
        )
    except ValidationError as error:
        return tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message=str(error),
        )

    try:
        tool = tool_registry.get(name=name)
    except KeyError:
        return tool_error(
            call_id,
            "unknown_tool",
            f"Unknown tool: {name}",
        )

    try:
        validated_arguments = tool.arguments_model.model_validate(arguments)
    except ValidationError as error:
        return tool_error(
            call_id,
            code="invalid_arguments",
            message=str(error),
        )

    feedback = _permission_feedback(
        call_id=call_id,
        name=name,
        arguments=validated_arguments,
        context=context,
        permission_policy=permission_policy
    )
    if feedback is not None:
        return feedback

    return PreparedToolCall(tool, validated_arguments)


EXPECTED_TOOL_ERRORS = (
    TimeoutExpired, ToolExecutionError, OSError, UnicodeError, ValueError,
)


def tool_exception_feedback(call_id: str, error: Exception) -> ChatCompletionToolMessageParam:
    """Normalize only documented execution failures; programming errors propagate."""
    if isinstance(error, ToolExecutionError):
        code, message = error.code, str(error)
    elif isinstance(error, TimeoutExpired):
        code, message = "tool_timeout", f"Tool execution exceeded {error.timeout} seconds."
    elif isinstance(error, WorkspaceConflictError):
        code, message = "file_changed", str(error)
    elif isinstance(error, FileNotFoundError):
        code, message = "file_not_found", str(error)
    elif isinstance(error, PermissionError):
        code, message = "permission_denied", str(error)
    elif isinstance(error, (OSError, UnicodeError)):
        code, message = "execution_failed", str(error)
    elif isinstance(error, ValueError):
        code, message = "invalid_arguments", str(error)
    else:
        raise error
    return tool_error(call_id, code, message)


def tool_success(call_id: str, output: ToolOutput) -> ChatCompletionToolMessageParam:
    return _tool_message(call_id, {"success": True, "result": output})


def record_tool_feedback(
    message: ChatCompletionToolMessageParam,
    recovery: ToolRecoveryState | None,
    *,
    prepared: PreparedToolCall | None = None,
) -> ChatCompletionToolMessageParam:
    """Record the outcome at its actual boundary, not from the error code alone."""
    if recovery is not None:
        payload = json.loads(message["content"])
        if payload["success"]:
            if prepared is None:
                raise ValueError("Successful feedback requires a prepared tool call.")
            recovery.record_success()
        else:
            recovery.record_failure(
                payload["error"]["code"], execution_started=prepared is not None,
                retry_safe=prepared.tool.retry_safe if prepared is not None else False,
            )
    return message


def replay_feedback(
    call_id: str, prepared: PreparedToolCall, recovery: ToolRecoveryState | None,
) -> ChatCompletionToolMessageParam | None:
    if recovery is not None and recovery.blocks_replay(prepared.tool, prepared.arguments):
        return tool_error(call_id, "tool_replay_blocked", "This validated action already succeeded in this run.")
    return None


def execute_tool_call(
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
    prepared = prepare_tool_call(
        call_id=call_id, name=name, arguments_json=arguments_json,
        context=context, tool_registry=tool_registry, permission_policy=permission_policy,
    )
    if not isinstance(prepared, PreparedToolCall):
        return record_tool_feedback(prepared, recovery_state)
    if prepared.tool.is_async:
        return record_tool_feedback(
            tool_error(call_id, "async_tool_required", "Use the async runtime for this tool."), recovery_state,
        )
    blocked = replay_feedback(call_id, prepared, recovery_state)
    if blocked is not None:
        return blocked

    try:
        output = cast(SyncToolHandler, prepared.tool.handler)(context, prepared.arguments)
    except EXPECTED_TOOL_ERRORS as error:
        return record_tool_feedback(tool_exception_feedback(call_id, error), recovery_state, prepared=prepared)
    return record_tool_feedback(tool_success(call_id, output), recovery_state, prepared=prepared)

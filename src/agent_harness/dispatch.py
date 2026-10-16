"""Validate and execute one tool call, returning correlated model feedback."""

import json
from subprocess import TimeoutExpired

from openai.types.chat import ChatCompletionToolMessageParam
from pydantic import ValidationError

from agent_harness.error import WorkspaceConflictError
from agent_harness.schema import ToolResult
from agent_harness.tool_registry import ToolContext, ToolRegistry
from agent_harness.validation import parse_json_object, require_nonblank_string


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


def execute_tool_call(
    *,
    call_id: str,
    name: str,
    arguments_json: str,
    context: ToolContext,
    tool_registry: ToolRegistry
) -> ChatCompletionToolMessageParam:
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

    try:
        output = tool.handler(context, validated_arguments)
    except TimeoutExpired as error:
        return tool_error(
            call_id=call_id,
            code="tool_timeout",
            message=f"Tool execution exceeded {error.timeout} seconds.",
        )
    except WorkspaceConflictError as error:
        return tool_error(
            call_id=call_id,
            code="file_changed",
            message=str(error),
        )
    except FileNotFoundError as error:
        return tool_error(
            call_id=call_id,
            code="file_not_found",
            message=str(error),
        )
    except PermissionError as error:
        return tool_error(
            call_id=call_id,
            code="permission_denied",
            message=str(error),
        )
    except (OSError, UnicodeError) as error:
        return tool_error(
            call_id=call_id,
            code="execution_failed",
            message=str(error),
        )
    except ValueError as error:
        return tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message=str(error),
        )

    return _tool_message(
        call_id=call_id,
        payload={
            "success": True,
            "result": output
        }
    )

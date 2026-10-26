from typing import Literal
from pydantic import TypeAdapter
from openai.types.chat import ChatCompletionMessageParam

from agent_harness.session_schema import (
    AssistantMessage,
    SessionMessage,
    ToolMessage,
    UserMessage,
    SystemMessage
)

_MESSAGE_LIST = TypeAdapter(list[SessionMessage])

def validate_history_protocol(
        messages: list[SessionMessage],
        *,
        mode: Literal["completed", "request"] = "completed"
) -> None:
    """Check protocol ordering after message fields have been validated."""
    if mode not in ["completed", "request"]:
        raise ValueError(f"Unknown history validation mode: {mode!r}.")

    if not messages or not isinstance(messages[0], SystemMessage):
        raise ValueError("History must begin with a system message.")

    expected_role = "user"
    pending_call_ids: set[str] = set()
    
    for message in messages[1:]:
        if message.role != expected_role:
            raise ValueError(
                f"Role {message.role!r} does not match expected role {expected_role!r}."
            )
        if isinstance(message, UserMessage):
            expected_role = "assistant"
        elif isinstance(message, AssistantMessage):
            if message.tool_calls:
                expected_role = "tool"
                for call in message.tool_calls:
                    if call.id in pending_call_ids:
                        raise ValueError("Tool call IDs must be unique within a batch.")
                    pending_call_ids.add(call.id)
            else:
                expected_role = "user"
        elif isinstance(message, ToolMessage):
            if message.tool_call_id not in pending_call_ids:
                raise ValueError("Tool result ID must match a pending call.")
            pending_call_ids.remove(message.tool_call_id)
            if not pending_call_ids:
                expected_role = "assistant"

    if mode == "completed":
        if (
            expected_role != "user"
            or not isinstance(messages[-1], AssistantMessage)
            or messages[-1].tool_calls
        ):
            raise ValueError("History must end after a final assistant answer.")
        return

    if pending_call_ids:
        raise ValueError("Request history must not contain pending tool calls.")
    if (
        expected_role != "assistant"
        or not isinstance(messages[-1], (UserMessage, ToolMessage))
    ):
        raise ValueError(
            "Request history must end with a user message "
            "or a complete batch of tool results."
        )


def validate_request_history(messages: list[ChatCompletionMessageParam]) -> None:
    validated = _MESSAGE_LIST.validate_python(messages, strict=True)
    validate_history_protocol(validated, mode="request")
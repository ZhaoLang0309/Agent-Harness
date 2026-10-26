"""Prepare copied conversation context and serialize assistant messages."""

from copy import deepcopy

from openai.types.chat import (
    ChatCompletionAssistantMessageParam,
    ChatCompletionMessage,
    ChatCompletionMessageParam,
)

from agent_harness.run_state import AgentRun
from agent_harness.history_validation import validate_request_history
from agent_harness.session_schema import UserMessage


def assistant_message_to_history(
    message: ChatCompletionMessage,
) -> ChatCompletionAssistantMessageParam:
    result: ChatCompletionAssistantMessageParam = {
        "role": "assistant",
    }
    if message.content is not None:
        result["content"] = message.content

    if message.tool_calls:
        tool_calls_list = []
        for call in message.tool_calls:
            if call.type != "function":
                raise ValueError(f"Tool type error: {call.type}")
            tool_calls_list.append(
                {
                    "id": call.id,
                    "type": "function",
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
            )
        result["tool_calls"] = tool_calls_list

    return result


def prepare_messages(
    *,
    user_input: str,
    system_prompt: str,
    previous_run: AgentRun | None,
    max_history_turns: int | None = None
) -> list[ChatCompletionMessageParam]:
    if previous_run is None:
        return [
            {
                "role": "system",
                "content": system_prompt,
            },
            {
                "role": "user",
                "content": user_input
            },
        ]

    if previous_run.termination_reason != "completed":
        raise ValueError("Previous run must be completed.")
    if (
        not previous_run.messages
        or previous_run.messages[0].get("role") != "system"
        or previous_run.messages[0].get("content") != system_prompt
    ):
        raise ValueError("Previous history must begin with the same system prompt.")
    if max_history_turns is None:
        retained = previous_run.messages
    elif max_history_turns == 1:
        retained = previous_run.messages[:1]
    else:
        turn_starts = [
            index for index, message in enumerate(previous_run.messages)
            if message["role"] == "user"
        ]
        start_index = turn_starts[-min(max_history_turns - 1, len(turn_starts))]
        retained = previous_run.messages[:1] + previous_run.messages[start_index:]
    messages = deepcopy(retained)
    messages.append(
        {
            "role": "user",
            "content": user_input
        }
    )
    return messages

def split_context_turns(
        *, 
        messages: list[ChatCompletionMessageParam]
) -> tuple[ChatCompletionMessageParam, list[list[ChatCompletionMessageParam]]]:
    validate_request_history(messages=messages)
    validated_messages = deepcopy(messages)
    system_message = validated_messages[0]
    turns = []
    current_turn = None

    for message in validated_messages[1:]:
        if message["role"] == "user":
            if current_turn is not None:
                turns.append(current_turn)
            current_turn = [message]
        else:
            current_turn.append(message)

    if current_turn is not None:
        turns.append(current_turn)

    return system_message, turns
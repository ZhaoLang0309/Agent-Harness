import json

from dataclasses import dataclass
from inspect import signature
from subprocess import TimeoutExpired
from uuid import uuid4
from copy import deepcopy

from openai.types.chat import (
    ChatCompletionMessage,
    ChatCompletionMessageParam,
    ChatCompletionToolMessageParam,
    ChatCompletionAssistantMessageParam,
)

from agent_harness.tool_registry import ToolRegistry
from agent_harness.error import WorkspaceConflictError
from agent_harness.providers.base import ChatModel
from agent_harness.tool_registry import ToolContext
from agent_harness.schema import ToolResult, TerminationReason
from agent_harness.event import (
    AgentEventHandler, 
    ModelRequestEvent,
    ToolStartedEvent,
    ToolFinishedEvent,
    RunFinishedEvent
    )

@dataclass
class AgentRun:
    answer: str | None
    termination_reason: TerminationReason
    model_calls: int
    messages: list[ChatCompletionMessageParam]
    tool_calls: int = 0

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

def _tool_error(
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
    if not isinstance(call_id, str) or not call_id.strip():
        raise ValueError("call_id must be a non-empty string.")
    
    if not isinstance(name, str) or not name.strip():
        return _tool_error(
            call_id=call_id,
            code="unknown_tool",
            message="Tool name must be a non-empty string."
        )

    if not isinstance(arguments_json, str):
        return _tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message="Tool arguments must be a JSON string.",
        )

    try:
        arguments = json.loads(arguments_json)
    except json.JSONDecodeError as error:
        return _tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message=f"Invalid JSON: {error.msg}.",
        )

    if not isinstance(arguments, dict):
        return _tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message="Tool arguments must decode to a JSON object.",
        )

    try:
        tool = tool_registry.get(name=name)
    except KeyError:
        return _tool_error(
            call_id,
            "unknown_tool",
            f"Unknown tool: {name}",
        )

    try:
        signature(tool.handler).bind(context, **arguments)
    except TypeError as error:
        return _tool_error(
            call_id,
            code="invalid_arguments",
            message=str(error),
        )

    try: 
        output = tool.handler(context, **arguments)
    except TimeoutExpired as error:
        return _tool_error(
            call_id=call_id,
            code="tool_timeout",
            message=f"Tool execution exceeded {error.timeout} seconds.",
        )
    except WorkspaceConflictError as error:
        return _tool_error(
            call_id=call_id,
            code="file_changed",
            message=str(error),
        )
    except FileNotFoundError as error:
        return _tool_error(
            call_id=call_id,
            code="file_not_found",
            message=str(error),
        )
    except PermissionError as error:
        return _tool_error(
            call_id=call_id,
            code="permission_denied",
            message=str(error),
        )
    except (OSError, UnicodeError) as error:
        return _tool_error(
            call_id=call_id,
            code="execution_failed",
            message=str(error),
        )
    except ValueError as error:
        return _tool_error(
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

def _assistant_message_to_history(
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

def _finish_run(
        *,
        result: AgentRun,
        run_id: str,
        on_event: AgentEventHandler | None
) -> AgentRun:
    if on_event is not None:
        on_event(RunFinishedEvent(
            run_id=run_id,
            model_calls=result.model_calls,
            termination_reason=result.termination_reason,
            tool_calls=result.tool_calls
        ))
    return result

def _prepare_messages(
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
        messages = deepcopy(previous_run.messages)
    else:
        if max_history_turns == 1:
            messages = deepcopy(previous_run.messages[:1])
        else:
            indexes = [index for index, message in enumerate(previous_run.messages) if message["role"] == "user"]
            start_index = indexes[-(min(max_history_turns-1, len(indexes)))]
            messages = deepcopy(previous_run.messages[:1] + previous_run.messages[start_index:])
    messages.append(
        {
            "role": "user",
            "content": user_input
        }
    )
    return messages


def run_agent(
        *,
        user_input: str,
        model: ChatModel,
        context: ToolContext,
        system_prompt: str,
        tool_registry: ToolRegistry,
        max_steps: int = 10,
        on_event: AgentEventHandler | None = None,
        max_tool_calls: int = 20,
        previous_run: AgentRun | None = None,
        max_history_turns: int | None = None
) -> AgentRun:
    if not isinstance(system_prompt, str) or not system_prompt.strip():
        raise ValueError("system_prompt must be a non-empty string.")
    
    if not isinstance(user_input, str) or not user_input.strip():
        raise ValueError("user_input must be a non-empty string.")
    
    if type(max_steps) is not int or max_steps < 1:
        raise ValueError("max_steps must be a positive integer.")

    if (
        max_history_turns is not None 
        and (type(max_history_turns) is not int or max_history_turns < 1)
    ):
        raise ValueError("max_history_turns must be either None or a positive integer.")

    if type(max_tool_calls) is not int or max_tool_calls < 1:
        raise ValueError("max_tool_calls must be a positive integer.")
    tool_calls = 0

    run_id = uuid4().hex

    tools = tool_registry.api_tools()

    messages: list[ChatCompletionMessageParam] = _prepare_messages(
        user_input=user_input,
        system_prompt=system_prompt,
        previous_run=previous_run,
        max_history_turns=max_history_turns
    )

    model_calls = 0

    for _ in range(max_steps):
        if on_event is not None:
            on_event(ModelRequestEvent(run_id=run_id, step=model_calls+1))
        response = model.generate(messages=messages, tools=tools)
        model_calls += 1
        choice = response.choices[0]
        assistant_message = choice.message
        messages.append(_assistant_message_to_history(assistant_message))

        is_tool_response = (
            choice.finish_reason == "tool_calls" 
            and bool(assistant_message.tool_calls)
            )
        is_final_response = (
            choice.finish_reason == "stop" 
            and not assistant_message.tool_calls
            and assistant_message.content is not None
            )
        
        if not (is_tool_response or is_final_response):
            result = AgentRun(
                answer=None,
                termination_reason="model_incomplete",
                model_calls=model_calls,
                messages=messages,
                tool_calls=tool_calls
            )
            return _finish_run(
                result=result,
                run_id=run_id,
                on_event=on_event
            )
        
        if is_tool_response:
            remaining = max_tool_calls - tool_calls
            requested_tool_calls = len(assistant_message.tool_calls)
            if  requested_tool_calls > remaining:
                for call in assistant_message.tool_calls:
                    tool_message: ChatCompletionToolMessageParam = _tool_error(
                                                                        call_id=call.id,
                                                                        code="tool_budget_exceeded",
                                                                        message=(
                                                                            f"Requested {requested_tool_calls} tool calls, "
                                                                            f"but only {remaining} remain. "
                                                                            "No tools in this batch were executed."
                                                                        )
                                                                    )
                    messages.append(tool_message)
                result = AgentRun(
                    answer=None,
                    termination_reason="tool_budget_exceeded",
                    model_calls=model_calls,
                    messages=messages,
                    tool_calls=tool_calls
                )
                return _finish_run(
                    result=result,
                    run_id=run_id,
                    on_event=on_event
                )
            for call in assistant_message.tool_calls:
                tool_calls += 1
                if on_event is not None:
                    on_event(ToolStartedEvent(
                        run_id=run_id,
                        step=model_calls, 
                        call_id=call.id, 
                        name=call.function.name
                    ))
                tool_message: ChatCompletionToolMessageParam = execute_tool_call(
                    call_id=call.id,
                    name=call.function.name,
                    arguments_json=call.function.arguments,
                    context=context,
                    tool_registry=tool_registry
                )
                messages.append(tool_message)
                if on_event is not None:
                    payload = json.loads(tool_message.get("content"))
                    on_event(ToolFinishedEvent(
                        run_id=run_id,
                        step=model_calls, 
                        call_id=call.id, 
                        name=call.function.name,
                        success=payload.get("success")
                    ))
            continue

        result = AgentRun(
            answer=assistant_message.content,
            termination_reason="completed",
            model_calls=model_calls,
            messages=messages,
            tool_calls=tool_calls
        )
        return _finish_run(
            result=result,
            run_id=run_id,
            on_event=on_event
        )
            
    result = AgentRun(
        answer=None,
        termination_reason="max_steps_exceeded",
        model_calls=model_calls,
        messages=messages,
        tool_calls=tool_calls
    )
    return _finish_run(
        result=result,
        run_id=run_id,
        on_event=on_event
    )
        

    
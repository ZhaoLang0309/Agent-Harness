import json
import time

from threading import Event
from dataclasses import dataclass, replace
from subprocess import TimeoutExpired
from uuid import uuid4
from copy import deepcopy
from pydantic import ValidationError

from openai.types.chat import (
    ChatCompletion,
    ChatCompletionMessage,
    ChatCompletionMessageParam,
    ChatCompletionToolParam,
    ChatCompletionToolMessageParam,
    ChatCompletionAssistantMessageParam,
)

from agent_harness.tool_registry import ToolRegistry
from agent_harness.config import RunLimits
from agent_harness.validation import parse_json_object, require_nonblank_string
from agent_harness.error import WorkspaceConflictError
from agent_harness.providers.base import ChatModel, ModelError
from agent_harness.tool_registry import ToolContext
from agent_harness.schema import ToolResult, TerminationReason
from agent_harness.usage import RunUsage
from agent_harness.retry import RetryPolicy, retry_delay_seconds, wait_for_retry
from agent_harness.event import (
    AgentEventHandler, 
    ModelRequestEvent,
    ModelResponseEvent,
    ModelFailedEvent,
    ModelRetryEvent,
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
    usage: RunUsage | None = None

def _accumulate_usage(
    usage: RunUsage,
    response: ChatCompletion,
) -> RunUsage:
    if response.usage is not None:
        return RunUsage(
            prompt_tokens=usage.prompt_tokens+response.usage.prompt_tokens,
            completion_tokens=usage.completion_tokens+response.usage.completion_tokens,
            total_tokens=usage.total_tokens+response.usage.total_tokens,
            reported_calls=usage.reported_calls+1,
            missing_calls=usage.missing_calls
        )
    else:
        return RunUsage(
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            total_tokens=usage.total_tokens,
            reported_calls=usage.reported_calls,
            missing_calls=usage.missing_calls+1
        )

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
    call_id = require_nonblank_string(call_id, name="call_id")

    try:
        name = require_nonblank_string(name, name="Tool name")
    except ValueError as error:
        return _tool_error(
            call_id=call_id,
            code="unknown_tool",
            message=str(error),
        )

    try:
        arguments = parse_json_object(arguments_json)
    except json.JSONDecodeError as error:
        return _tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message=f"Invalid JSON: {error.msg}.",
        )

    except ValidationError as error:
        return _tool_error(
            call_id=call_id,
            code="invalid_arguments",
            message=str(error),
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
        validated_arguments = tool.arguments_model.model_validate(arguments)
    except ValidationError as error:
        return _tool_error(
            call_id,
            code="invalid_arguments",
            message=str(error),
        )

    try: 
        output = tool.handler(context, validated_arguments)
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

def _model_response_event(
        response: ChatCompletion,
        *,
        run_id: str,
        step: int,
        elapsed_seconds: float,
        attempt: int
) -> ModelResponseEvent:
    if response.usage is not None:
        prompt_tokens = response.usage.prompt_tokens
        completion_tokens = response.usage.completion_tokens
        total_tokens = response.usage.total_tokens
    else:
        prompt_tokens = completion_tokens = total_tokens = None
    return ModelResponseEvent(
        run_id=run_id,
        step=step,
        elapsed_seconds=elapsed_seconds,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        attempt=attempt
    )

def _model_failed_event(
        error: Exception,
        *,
        run_id: str,
        step: int,
        elapsed_seconds: float,
        attempt: int
) -> ModelFailedEvent:
    if isinstance(error, ModelError):
        return ModelFailedEvent(
            run_id=run_id,
            step=step,
            elapsed_seconds=elapsed_seconds,
            category=error.category,
            retryable=error.retryable,
            message=str(error),
            status_code=error.status_code,
            attempt=attempt
        )
    return ModelFailedEvent(
        run_id=run_id,
        step=step,
        elapsed_seconds=elapsed_seconds,
        category="unknown",
        retryable=False,
        message="Model request failed unexpectedly.",
        status_code=None,
        attempt=attempt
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
            tool_calls=result.tool_calls,
            usage=result.usage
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

def _cancel_run(
    *,
    messages: list[ChatCompletionMessageParam],
    model_calls: int,
    tool_calls: int,
    run_id: str,
    on_event: AgentEventHandler | None,
    pending_call_ids: list[str],
    usage: RunUsage | None = None
) -> AgentRun:
    for id in pending_call_ids:
        messages.append(
            _tool_error(
                call_id=id,
                code="cancelled",
                message="Agent run cancelled before this tool call."
            )
        )
    return _finish_run(
        result=AgentRun(
            answer=None,
            termination_reason="cancelled",
            model_calls=model_calls,
            messages=messages,
            tool_calls=tool_calls,
            usage=usage
        ),
        run_id=run_id,
        on_event=on_event
    )

def _generate_with_retries(
        *,
        model: ChatModel,
        messages: list[ChatCompletionMessageParam],
        tools: list[ChatCompletionToolParam],
        run_id: str,
        step: int,
        retry_policy: RetryPolicy,
        on_event: AgentEventHandler | None = None,
        cancel_event: Event | None = None
) -> tuple[ChatCompletion, float, int] | None:
    for attempt in range(1, retry_policy.max_retries + 2):
        if cancel_event is not None and cancel_event.is_set():
            return None
        if on_event is not None:
            on_event(ModelRequestEvent(run_id=run_id, step=step, attempt=attempt))
        if cancel_event is not None and cancel_event.is_set():
            return None
        start_time = time.perf_counter()
        try:
            response = model.generate(messages=messages, tools=tools)
        except Exception as error:
            elapsed_time = time.perf_counter() - start_time
            if on_event is not None:
                on_event(_model_failed_event(
                    error=error, 
                    run_id=run_id, 
                    step=step, 
                    elapsed_seconds=elapsed_time,
                    attempt=attempt
                ))
            if (
                isinstance(error, ModelError)
                and error.retryable is True
                and attempt <= retry_policy.max_retries
            ):
                if cancel_event is not None and cancel_event.is_set():
                    return None
                delay = retry_delay_seconds(retry_number=attempt, policy=retry_policy)
                if on_event is not None:
                    on_event(ModelRetryEvent(
                        run_id=run_id,
                        step=step,
                        attempt=attempt,
                        delay_seconds=delay
                    ))
                if wait_for_retry(delay_seconds=delay, cancel_event=cancel_event):
                    continue
                else:
                    return None
            raise
        return response, time.perf_counter() - start_time, attempt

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
        cancel_event: Event | None = None
) -> AgentRun:
    execution_context = replace(context, cancel_event=cancel_event)
    system_prompt = require_nonblank_string(system_prompt, name="system_prompt")
    user_input = require_nonblank_string(user_input, name="user_input")
    usage = RunUsage()

    tool_calls = 0

    run_id = uuid4().hex

    tools = tool_registry.api_tools()

    messages: list[ChatCompletionMessageParam] = _prepare_messages(
        user_input=user_input,
        system_prompt=system_prompt,
        previous_run=previous_run,
        max_history_turns=limits.max_history_turns
    )

    model_calls = 0

    for _ in range(limits.max_steps):
        result = _generate_with_retries(
            model=model,
            messages=messages,
            tools=tools,
            run_id=run_id,
            step=model_calls+1,
            retry_policy=limits.retry,
            on_event=on_event,
            cancel_event=cancel_event
        )
        if result is None:
            return _cancel_run(
                messages=messages,
                model_calls=model_calls,
                tool_calls=tool_calls,
                run_id=run_id,
                on_event=on_event,
                pending_call_ids=[],
                usage=usage
            )
        response, elapsed_time, attempt = result
        model_calls += 1
        usage=_accumulate_usage(usage=usage, response=response)
        if on_event is not None:
            on_event(_model_response_event(
                response=response,
                run_id=run_id,
                step=model_calls,
                elapsed_seconds=elapsed_time,
                attempt=attempt
            ))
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
            return _finish_run(
                result=AgentRun(
                    answer=None,
                    termination_reason="model_incomplete",
                    model_calls=model_calls,
                    messages=messages,
                    tool_calls=tool_calls,
                    usage=usage
                ),
                run_id=run_id,
                on_event=on_event
            )
        if cancel_event is not None and cancel_event.is_set():
            return _cancel_run(
                messages=messages,
                model_calls=model_calls,
                tool_calls=tool_calls,
                run_id=run_id,
                on_event=on_event,
                pending_call_ids=(
                    [call.id for call in assistant_message.tool_calls] 
                    if is_tool_response else []
                ),
                usage=usage
            )
        if is_tool_response:
            remaining = limits.max_tool_calls - tool_calls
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
                return _finish_run(
                    result=AgentRun(
                        answer=None,
                        termination_reason="tool_budget_exceeded",
                        model_calls=model_calls,
                        messages=messages,
                        tool_calls=tool_calls,
                        usage=usage
                    ),
                    run_id=run_id,
                    on_event=on_event
                )
            for i, call in enumerate(assistant_message.tool_calls):
                if cancel_event is not None and cancel_event.is_set():
                    return _cancel_run(
                        messages=messages,
                        model_calls=model_calls,
                        tool_calls=tool_calls,
                        run_id=run_id,
                        on_event=on_event,
                        pending_call_ids=[call.id for call in assistant_message.tool_calls[i:]],
                        usage=usage
                    )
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
                    context=execution_context,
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
            if cancel_event is not None and cancel_event.is_set():
                return _cancel_run(
                    messages=messages,
                    model_calls=model_calls,
                    tool_calls=tool_calls,
                    run_id=run_id,
                    on_event=on_event,
                    pending_call_ids=[],
                    usage=usage
                )
            continue

        return _finish_run(
            result=AgentRun(
                answer=assistant_message.content,
                termination_reason="completed",
                model_calls=model_calls,
                messages=messages,
                tool_calls=tool_calls,
                usage=usage
            ),
            run_id=run_id,
            on_event=on_event
        )
            
    return _finish_run(
        result=AgentRun(
            answer=None,
            termination_reason="max_steps_exceeded",
            model_calls=model_calls,
            messages=messages,
            tool_calls=tool_calls,
            usage=usage
        ),
        run_id=run_id,
        on_event=on_event
    )

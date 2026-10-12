import os
import json

from pathlib import Path
from dataclasses import asdict
from tempfile import NamedTemporaryFile

from agent_harness.agent_loop import AgentRun

def _validate_message_history(
        messages: list[dict]
) -> None:
    expected_role = "user"
    pending_call_ids: set[str] = set()
    for message in messages[1:]:
        if message["role"] != expected_role:
            raise ValueError(f"role {message["role"]} dose not match the expected role {expected_role}.")
        if message["role"] == "user":
            expected_role = "assistant"
            if type(message.get("content")) is not str:
                raise ValueError("content of user message must be a string.")
        elif message["role"] == "assistant":
            calls = message.get("tool_calls")
            if calls is not None and not isinstance(calls, list):
                raise ValueError("tool_calls must be a list or None.")
            if calls:
                expected_role = "tool"
                if message.get("content") is not None and type(message.get("content")) is not str:
                    raise ValueError("content must be a string or None when having tool_calls")
                for call in calls:
                    if type(call) is not dict:
                        raise ValueError("each tool call must be a dictionary.")
                    call_id = call.get("id")
                    if type(call_id) is not str or not call_id.strip():
                        raise ValueError("tool call ID must be a nonblank string.")
                    if call.get("type") != "function":
                        raise ValueError("tool call type must be function.")
                    if (
                        not call.get("function") 
                        or type(call["function"]) is not dict 
                        or type(call["function"].get("name")) is not str
                        or type(call["function"].get("arguments")) is not str
                    ):
                        raise ValueError("function must be a dictionary, and the value of name and argument must be string")
                    if call["id"] in pending_call_ids:
                        raise ValueError("tool call id can not repeat in the same batch.")
                    pending_call_ids.add(call["id"])
            else:
                if type(message.get("content")) is not str:
                    raise ValueError("content must be a string when no tool_calls.")
                expected_role = "user"

        elif message["role"] == "tool":
            if type(message.get("content")) is not str:
                raise ValueError("content of tool message must be a string.")
            if type(message.get("tool_call_id")) is not str or message.get("tool_call_id") not in pending_call_ids:
                raise ValueError("tool_call_id must be a string insides pending_call_ids")
            pending_call_ids.remove(message.get("tool_call_id"))
            if not pending_call_ids:
                expected_role = "assistant"
    if expected_role != "user":
        raise ValueError("the last assistant message does not finished.")

def _validate_session_payload(payload: object) -> None:
    payload_keys = {"version", "run"}
    if not isinstance(payload, dict) or payload.keys() != payload_keys:
        raise ValueError(f"payload must be a dictionary containing keys: {json.dumps(sorted(payload_keys))}.")
    
    if type(payload["version"]) is not int or payload["version"] != 1:
        raise ValueError("version must be integer 1.")

    run_keys = {"answer", "termination_reason", "model_calls", "tool_calls", "messages"}
    if not isinstance(payload["run"], dict) or payload["run"].keys() != run_keys:
        raise ValueError(f"run must be a dictionary containing keys: {json.dumps(sorted(run_keys))}.")
    
    run = payload["run"]
    if type(run["termination_reason"]) is not str or run["termination_reason"] != "completed":
        raise ValueError("termination_reason must be string \"completed\".")

    if type(run["answer"]) is not str:
        raise ValueError("answer must be a string.")

    if type(run["model_calls"]) is not int or run["model_calls"] < 1:
        raise ValueError("model_calls must be a positive integer.")

    if type(run["tool_calls"]) is not int or run["tool_calls"] < 0:
        raise ValueError("tool_calls must be a non-negative integer.")

    if (
        not isinstance(run["messages"], list) 
        or len(run["messages"]) < 3
        or not all(isinstance(message, dict) for message in run["messages"])
    ):
        raise ValueError("messages must be a list of dictionary and contain at least three items.")

    messages = run["messages"]
    roles = {"system", "user", "assistant", "tool"}
    for message in messages:
        if (
            message.get("role") is None 
            or type(message["role"]) is not str 
            or not message.get("role") in roles
        ):
            raise ValueError("role invalid.")

    if (
        messages[0]["role"] != "system" 
        or messages[0].get("content") is None 
        or type(messages[0]["content"]) is not str
        or not messages[0]["content"].strip()
    ):
        raise ValueError("In the frist message, the role must be system and the content must be a non-empty string.")

    if (
        messages[-1]["role"] != "assistant" 
        or messages[-1].get("content") is None 
        or type(messages[-1]["content"]) is not str
        or messages[-1]["content"] != run["answer"]
        or messages[-1].get("tool_calls")
    ):
        raise ValueError("In the last message, the role must be assistant, " \
        "the content must equal to the answer and dose not have non-empty tool_calls.")

    _validate_message_history(messages=messages)

def save_session(
        *,
        path: Path,
        run: AgentRun
) -> None:
    payload = {
        "version": 1,
        "run": asdict(run)
    }
    _validate_session_payload(payload=payload)
    content = json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False,
        indent=2
    )
    temporary_path: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}",
            suffix=".tmp",
            delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)

        os.replace(temporary_path, path)
    
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

def load_session(
        *,
        path: Path
) -> AgentRun:
    with path.open("r", encoding="utf-8") as source:
        content = source.read()
    payload = json.loads(content)
    _validate_session_payload(payload=payload)
    run = payload["run"]
    return AgentRun(
        answer=run["answer"],
        termination_reason=run["termination_reason"],
        model_calls=run["model_calls"],
        tool_calls=run["tool_calls"],
        messages=run["messages"]   
    )


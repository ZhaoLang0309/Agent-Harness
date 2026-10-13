import json
import os
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import cast

from openai.types.chat import ChatCompletionMessageParam

from agent_harness.agent_loop import AgentRun
from agent_harness.usage import RunUsage
from agent_harness.session_schema import (
    AssistantMessage,
    SessionMessage,
    SessionPayload,
    ToolMessage,
    UserMessage,
)


def _validate_message_history(messages: list[SessionMessage]) -> None:
    """Check protocol ordering after message fields have been validated."""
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

    if expected_role != "user":
        raise ValueError("History must end after a final assistant answer.")


def _validate_session_payload(payload: object) -> SessionPayload:
    session = SessionPayload.model_validate(payload)
    _validate_message_history(session.run.messages)
    return session


def save_session(
        *,
        path: Path,
        run: AgentRun
) -> None:
    payload = {
        "version": 1,
        "run": asdict(run)
    }
    session = _validate_session_payload(payload=payload)
    content = json.dumps(
        session.model_dump(exclude_unset=True),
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
    run = _validate_session_payload(payload=payload).run
    return AgentRun(
        answer=run.answer,
        termination_reason=run.termination_reason,
        model_calls=run.model_calls,
        tool_calls=run.tool_calls,
        messages=cast(
            list[ChatCompletionMessageParam],
            [message.model_dump(exclude_unset=True) for message in run.messages],
        ),
        usage=run.usage
    )

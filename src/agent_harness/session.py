import json
import os
from dataclasses import asdict
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import cast

from openai.types.chat import ChatCompletionMessageParam

from agent_harness.history_validation import validate_history_protocol
from agent_harness.run_state import AgentRun
from agent_harness.session_schema import SessionPayload


def _validate_session_payload(payload: object) -> SessionPayload:
    session = SessionPayload.model_validate(payload)
    validate_history_protocol(session.run.messages)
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
    write_text_atomic(path=path, content=content)


def write_text_atomic(*, path: Path, content: str) -> None:
    """Replace a local snapshot only after its complete content has been written."""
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

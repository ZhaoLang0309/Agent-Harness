import json
from os import SEEK_END
from pathlib import Path
from dataclasses import asdict
from typing import TextIO

from agent_harness.event import AgentEvent

def serialize_agent_event(event: AgentEvent) -> str:
    payload = asdict(event)
    if event.kind == "run_finished" and event.usage is not None:
        payload["usage"] = event.usage.model_dump(mode="json")
    return json.dumps(
        payload,
        ensure_ascii=False,
        allow_nan=False
    )

class JsonlTraceWriter:
    def __init__(self, path: Path) -> None:
        try:
            with path.open("rb") as file:
                file.seek(0, SEEK_END)
                if file.tell() > 0:
                    file.seek(-1, SEEK_END)
                    if file.read(1) != b"\n":
                        raise ValueError("Trace file must end with newline before appending.")
        except FileNotFoundError:
            pass

        self._stream: TextIO = path.open(
            "a",
            encoding="utf-8",
            newline="\n"
        )

    def __call__(self, event: AgentEvent) -> None:
        line = serialize_agent_event(event)
        self._stream.write(line + "\n")
        self._stream.flush()

    def close(self) -> None:
        self._stream.close()
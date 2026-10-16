from dataclasses import dataclass
from pydantic import BaseModel, ConfigDict
from pathlib import Path
from threading import Event
from collections.abc import Callable

from agent_harness.schema import JSONValue
from agent_harness.validation import NonblankString

@dataclass(frozen=True)
class ToolPermissionRequest:
    call_id: str
    name: str
    arguments: dict[str, JSONValue]
    workspace: Path
    cancel_event: Event | None = None

class PermissionDecision(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        frozen=True,
        validate_default=True,
    )
    allowed: bool
    reason: NonblankString

type ToolPermissionPolicy = Callable[[ToolPermissionRequest], PermissionDecision]
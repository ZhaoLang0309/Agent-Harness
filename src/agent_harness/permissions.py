from dataclasses import dataclass
from pathlib import Path
from threading import Event
from collections.abc import Callable

from agent_harness.schema import JSONObject
from agent_harness.validation import FrozenModel, NonblankString

@dataclass(frozen=True)
class ToolPermissionRequest:
    call_id: str
    name: str
    arguments: JSONObject
    workspace: Path
    cancel_event: Event | None = None

class PermissionDecision(FrozenModel):
    allowed: bool
    reason: NonblankString

type ToolPermissionPolicy = Callable[[ToolPermissionRequest], PermissionDecision]

import os
import sys
import json
import select
from typing import Literal
from threading import Event

from agent_harness.permissions import ToolPermissionRequest, PermissionDecision

type ApprovalMode = Literal["ask", "allow", "deny"]

def _format_permission_request(request: ToolPermissionRequest) -> str:
    meta = {
        "call_id": request.call_id,
        "name": request.name,
        "workspace": str(request.workspace),
        "arguments": request.arguments
    }

    meta_string = json.dumps(
        meta,
        ensure_ascii=True,
        indent=2,
        sort_keys=True,
        allow_nan=False
    )

    return (
        f"Tool approval required:\n{meta_string}\n"
        "Allow this tool call? [y/N]: "
    )

def _read_approval_line(
        *,
        cancel_event: Event | None,
) -> str | None:
    if cancel_event is not None and cancel_event.is_set():
        return None

    fd = sys.stdin.fileno()
    buffer = bytearray()

    while True:
        if cancel_event is not None and cancel_event.is_set():
            return None

        readable, _, _ = select.select([fd], [], [], 0.1)

        if cancel_event is not None and cancel_event.is_set():
            return None
        if not readable:
            continue

        chunk = os.read(fd, 1)

        if chunk == b"":
            if cancel_event is not None:
                cancel_event.set()
            return None

        if chunk == b"\n":
            return buffer.decode("utf-8", errors="replace")

        buffer.extend(chunk)

class ConsolePermissionPolicy:
    def __init__(self, *, mode: ApprovalMode):
        if mode not in ("ask", "allow", "deny"):
            raise ValueError(f"Unknown approval mode: {mode}.")
        self.mode = mode

    def __call__(self, request: ToolPermissionRequest) -> PermissionDecision:
        if request.cancel_event is not None and request.cancel_event.is_set():
            return PermissionDecision(
                allowed=False,
                reason="Tool approval cancelled."
            )
        match self.mode:
            case "allow":
                return PermissionDecision(
                    allowed=True,
                    reason="Allowed by CLI approval mode."
                )
            case "deny":
                return PermissionDecision(
                    allowed=False,
                    reason="Denied by CLI approval mode."
                )
            case "ask":
                if sys.stdin.isatty() and sys.stderr.isatty():
                    print(
                        _format_permission_request(request=request),
                        file=sys.stderr,
                        end="",
                        flush=True
                    )
                    answer = _read_approval_line(cancel_event=request.cancel_event)
                    if (
                        answer is None
                        or (request.cancel_event is not None and request.cancel_event.is_set())
                    ):
                        return PermissionDecision(
                            allowed=False,
                            reason="Tool approval cancelled."
                        )
                    allowed = answer.strip().lower() in ("y", "yes")
                    return PermissionDecision(
                        allowed=allowed,
                        reason="Approved by user." if allowed else "Denied by user."
                    )
                else:
                    return PermissionDecision(
                        allowed=False,
                        reason="Tool approval requires an interactive terminal."
                    )

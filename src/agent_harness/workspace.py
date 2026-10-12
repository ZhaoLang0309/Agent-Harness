import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from agent_harness.tool_registry import ToolContext
from agent_harness.error import WorkspaceConflictError
from agent_harness.validation import require_nonblank_string

def resolve_workspace_file(
        context: ToolContext,
        path: str,
) -> Path:
    path = require_nonblank_string(path, name="path")

    requested_path = Path(path)
    if requested_path.is_absolute():
        raise ValueError("path must be relative to the workspace.")

    target = (context.workspace / requested_path).resolve(strict=True)

    if not target.is_relative_to(context.workspace):
        raise ValueError("path escapes the workspace.")

    if not target.is_file():
        raise ValueError("path must refer to a regular file.")

    return target

def ensure_file_unchanged(
        target: Path,
        expected_content: str,
) -> None:
    with target.open("r", encoding="utf-8", newline="") as source:
        content = source.read()
    if content != expected_content:
        raise WorkspaceConflictError("File changed after it was read. Read it again before editing.")
    return None

def write_atomic_text(
        target: Path, 
        content: str,
        *,
        expected_content: str
) -> None:
    permissions = stat.S_IMODE(target.stat().st_mode)
    temporary_path: Path | None = None

    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            dir=target.parent,
            prefix=f".{target.name}",
            suffix=".tmp",
            delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(content)

        temporary_path.chmod(permissions)
        ensure_file_unchanged(target=target, expected_content=expected_content)
        os.replace(temporary_path, target)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

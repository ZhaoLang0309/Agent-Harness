import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from agent_harness.tool_registry import ToolContext

def resolve_workspace_file(
        context: ToolContext,
        path: str,
) -> Path:
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty string.")

    requested_path = Path(path)
    if requested_path.is_absolute():
        raise ValueError("path must be relative to the workspace.")

    target = (context.workspace / requested_path).resolve(strict=True)

    if not target.is_relative_to(context.workspace):
        raise ValueError("path escapes the workspace.")

    if not target.is_file():
        raise ValueError("path must refer to a regular file.")

    return target

def write_atomic_text(target: Path, content:str) -> None:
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
        os.replace(temporary_path, target)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
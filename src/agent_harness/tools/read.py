from itertools import islice
from pathlib import Path

from agent_harness.tool_registry import (
    ToolContext,
    ToolOutput,
    registry
)

MAX_OUTPUT_CHARS = 20_000

@registry.register(
    name="read",
    description=(
        "Read a UTF-8 text file inside a workspace. "
        "Return numbered lines. Use offset and limit for padination."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File path relative to the workspace.",
            },
            "offset": {
                "type": "integer",
                "minimum": 1,
                "description": "First line to read, starting at 1.",
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": 500,
                "description": "Maximum lines to read. Defaults to 200.",
            },
        },
        "required": ["path"],
        "additionalProperties": False,
    },
)
def read(
    context: ToolContext,
    path: str,
    offset: int = 1,
    limit: int = 200,
) -> ToolOutput:
    if not isinstance(path, str) or not path.strip():
        raise ValueError("path must be a non-empty string.")

    if type(offset) is not int or offset < 1:
        raise ValueError("offset must be a positive integer")

    if type(limit) is not int or not 1 <= limit <= 500:
        raise ValueError("limit must be an integer from 1 to 500.")

    requested_path = Path(path)
    if requested_path.is_absolute():
        raise ValueError("path must be relative to the workspace.")

    target = (context.workspace / requested_path).resolve(strict=True)

    if not target.is_relative_to(context.workspace):
        raise ValueError("path escapes the workspace.")

    if not target.is_file():
        raise ValueError("path must refer to a regular file.")

    with target.open("r", encoding="utf-8") as source:
        page = list(islice(source, offset-1, offset+limit))

    selected_lines = page[:limit]
    content = "\n".join(
        f"{number}: {line.rstrip('\n')}"
        for number, line in enumerate(selected_lines, start=offset)
    )

    return {
        "path": target.relative_to(context.workspace).as_posix(),
        "offset": offset,
        "line_count": len(selected_lines),
        "content": content[:MAX_OUTPUT_CHARS],
        "has_more_lines": len(page) > limit,
        "content_truncated": len(content) > MAX_OUTPUT_CHARS,
    }
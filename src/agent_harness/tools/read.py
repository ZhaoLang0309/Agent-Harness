from itertools import islice

from pydantic import Field

from agent_harness.schema import ToolOutput
from agent_harness.tool_registry import (
    ToolArguments,
    ToolContext,
    registry
)
from agent_harness.validation import NonblankString, PositiveInteger
from agent_harness.workspace import resolve_workspace_file


MAX_OUTPUT_CHARS = 20_000


class ReadArguments(ToolArguments):
    path: NonblankString = Field(description="File path relative to the workspace.")
    offset: PositiveInteger = Field(default=1, description="First line to read, starting at 1.")
    limit: int = Field(default=200, ge=1, le=500, description="Maximum lines to read.")


@registry.register(
    name="read",
    description=(
        "Read a UTF-8 text file inside a workspace. "
        "Return numbered lines. Use offset and limit for pagination."
    ),
    arguments_model=ReadArguments,
    retry_safe=True,
)
def read(
    context: ToolContext,
    arguments: ReadArguments,
) -> ToolOutput:
    target = resolve_workspace_file(context, arguments.path)
    with target.open("r", encoding="utf-8") as source:
        page = list(islice(source, arguments.offset-1, arguments.offset+arguments.limit))

    selected_lines = page[:arguments.limit]
    content = "\n".join(
        f"{number}: {line.rstrip('\n')}"
        for number, line in enumerate(selected_lines, start=arguments.offset)
    )

    return {
        "path": target.relative_to(context.workspace).as_posix(),
        "offset": arguments.offset,
        "line_count": len(selected_lines),
        "content": content[:MAX_OUTPUT_CHARS],
        "has_more_lines": len(page) > arguments.limit,
        "content_truncated": len(content) > MAX_OUTPUT_CHARS,
    }

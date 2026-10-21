from pydantic import Field

from agent_harness.schema import ToolOutput
from agent_harness.tool_registry import ToolArguments, ToolContext, registry
from agent_harness.validation import NonblankString, NonemptyString
from agent_harness.workspace import resolve_workspace_file, write_atomic_text


class EditArguments(ToolArguments):
    path: NonblankString = Field(description="File path relative to the workspace.")
    old_text: NonemptyString = Field(description="Exact non-empty text to replace.")
    new_text: str = Field(description="Replacement text. May be empty.")


@registry.register(
    name="edit",
    description=(
        "Replace one exact occurrence of text in an existing UTF-8 file "
        "inside the workspace. Read the file before editing. "
        "The old text must occur exactly once. "
        "An empty replacement deletes the matched text."
    ),
    arguments_model=EditArguments,
)
def edit(
    context: ToolContext,
    arguments: EditArguments,
) -> ToolOutput:
    old_text = arguments.old_text
    new_text = arguments.new_text
    target = resolve_workspace_file(context, arguments.path)
    with target.open("r", encoding="utf-8", newline="") as source:
        content = source.read()

    start = content.find(old_text)
    if start == -1:
        raise ValueError("old_text not found.")

    if content.find(old_text, start+1) != -1:
        raise ValueError("old_text is not unique.")

    updated_content = content[: start] + new_text + content[start + len(old_text):]
    changed = updated_content != content
    if changed:
        write_atomic_text(target=target, content=updated_content, expected_content=content)

    return {
        "path": target.relative_to(context.workspace).as_posix(),
        "replacements": 1,
        "changed": changed
    }

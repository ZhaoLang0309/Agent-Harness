from agent_harness.schema import ToolOutput
from agent_harness.tool_registry import ToolContext, registry
from agent_harness.workspace import resolve_workspace_file, write_atomic_text


@registry.register(
    name="edit",
    description=(
        "Replace one exact occurrence of text in an existing UTF-8 file "
        "inside the workspace. Read the file before editing. "
        "The old text must occur exactly once. "
        "An empty replacement deletes the matched text."
    ),
    parameters={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File path relative to the workspace.",
            },
            "old_text": {
                "type": "string",
                "minLength": 1,
                "description": "Exact non-empty text to replace.",
            },
            "new_text": {
                "type": "string",
                "description": "Replacement text. May be empty.",
            },
        },
        "required": ["path", "old_text", "new_text"],
        "additionalProperties": False,
    },
)
def edit(
    context: ToolContext,
    path: str,
    old_text: str,
    new_text: str,
) -> ToolOutput:
    if not isinstance(old_text, str) or old_text == "":
        raise ValueError("old_text must be a non-empty string.")

    if not isinstance(new_text, str):
        raise ValueError("new_text must be a string.")
    
    target = resolve_workspace_file(context, path)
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
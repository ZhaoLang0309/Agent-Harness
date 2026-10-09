# Agent Harness

A Python agent engineering learning project, built from first principles toward a useful coding assistant.

## Run

Requires Python 3.13 or newer and uv.

```bash
uv sync
```

Set `DEEPSEEK_API_KEY` in your environment or a local `.env` file. Optionally set `DEEPSEEK_MODEL`. Local environment files are excluded from Git.

Run the connection example from the repository root. This makes a real API request:

```bash
uv run python -m agent_harness.providers.deepseek
```

Inspect tool discovery without making an API request:

```bash
uv run python -c 'from agent_harness.tool_registry import discover_tools, registry; discover_tools(); print([tool["function"]["name"] for tool in registry.api_tools()])'
```

Tool discovery returns both `bash` and `read`. The project uses an installable `src/agent_harness/` package with consistent `agent_harness.*` imports.

## Current Status

- DeepSeek Chat Completions adapter with thinking disabled.
- Decorator-based tool registration and trusted local module discovery.
- Workspace-bound `bash` and paginated `read` tools.
- Shared schema types from the initial agent-loop exercise.

The real-model agent loop and dispatcher are the next exercise and are not implemented in this snapshot. The earlier addition example and test suite are not present in the current source tree.

The Bash tool executes local commands. A working directory is not a sandbox. Process-tree cancellation, bounded capture memory, and runtime permission controls are future work.

## Read

- `src/agent_harness/schema.py`: initial internal message and run-result types.
- `src/agent_harness/providers/deepseek.py`: model transport and connection example.
- `src/agent_harness/tool_registry.py`: tool metadata, execution context, and discovery.
- `src/agent_harness/tools/`: built-in Bash and file-reading tools.
- `docs/schemas.md`: contract semantics and public reference.
- `tasks/plan.md`: product and learning roadmap.
- `tasks/todo.md`: current exercises and checkpoints.

The mentor provides complete reference files for the learner to transcribe. The learner independently implements core agent behavior. Conversations use Chinese; code, comments, and documentation use English. File edits require an explicit request, and subsequent commits are made manually by the learner.

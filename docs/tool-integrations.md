# Tool Integrations and Explicit Instructions

## Supported Foundation

The CLI defaults to the synchronous runtime. `--async` selects the async runtime;
`--stream` and `--mcp-config PATH` also select it. Both run and chat support these
options. Existing run limits, approvals, traces, session compatibility, and exit
codes remain shared. These are local CLI/Python integrations, not a hosted service.

| Module | Responsibility |
| --- | --- |
| tool_registry.py | SyncToolHandler / AsyncToolHandler types and async handler detection |
| dispatch.py | Shared argument preparation, permission decisions, expected failures, correlated feedback |
| async_dispatch.py | Owned worker for synchronous work; cancellable native async execution |
| json_schema.py | Remote JSON Schema adaptation to the existing ToolArguments contract |
| mcp_client.py | Explicit config, connection ownership, discovery snapshot, native tool wrappers |
| instructions.py | Bounded, explicit workspace instruction loading |
| cli_async.py | Async command/chat assembly, provisional display, signal handling, resource closure |

## Native Async Tools

Register an `async def` handler or callable with async `__call__` through the
existing ToolRegistry.register decorator. Selection preserves its definition.
The async dispatcher runs argument validation and the synchronous permission
policy in an owned worker, then awaits the native handler on the event loop.
Blocking tool handlers still use the existing worker bridge. Unexpected handler
exceptions propagate; documented execution failures become correlated feedback.

The synchronous dispatcher returns `async_tool_required` for a native async
handler without invoking it or creating a coroutine. Sync wrappers returning
awaitables are not supported; declare the handler async explicitly.

ToolExecutionError carries a safe domain code/message for expected adapter
failures. Native operation cancellation waits for its local finally blocks.
Cancellation of a remote request cannot prove that remote side effects stopped.

## One Local MCP Server

This slice intentionally targets the locked MCP Python SDK 1.x API (`mcp<2`),
using ClientSession and stdio_client. SDK major upgrades require a separate
interface review. See the official [1.x client documentation](https://github.com/modelcontextprotocol/python-sdk/blob/v1.x/docs/client.md).
No custom JSON-RPC transport or unofficial MCP implementation is introduced.

`MCPStdioConfig` accepts name, command, args, env, cwd, and timeout_seconds.
`load_mcp_config(path)` reads at most 65,536 bytes and resolves cwd relative to
the config file. Unknown fields, blank commands, invalid namespaces, nonfinite
or nonpositive timeouts fail. Commands use an argument vector, never a shell;
variables in args/env are literal. The SDK supplies its minimal default
environment plus explicit config.env, rather than the caller's full environment.
Choose a trusted command: connection startup executes it before tool approval.

Example config (replace both absolute paths):

```json
{
  "name": "demo",
  "command": "/absolute/path/Agent-Harness/.venv/bin/python",
  "args": ["/absolute/path/Agent-Harness/examples/mcp_server.py"],
  "timeout_seconds": 10.0
}
```

`async with connect_mcp(config, base_registry=...) as tools` yields a copy of
the registry with discovered names `mcp_<namespace>_<remote_name>`. Names must
fit `[a-zA-Z0-9_-]{1,64}`; unsupported names and collisions fail before yielding,
without changing the supplied registry. Discovery follows cursors with limits
of 100 pages and 1,000 tools, rejects repeated cursors, and bounds each schema.
It is a connection-time snapshot; no hot discovery or implicit reconnect occurs.

JSON Schema validates inputs locally before permission approval, without
coercion. Required fields, nested values, local references, and additional
properties retain the schema's meaning. External references are never fetched.
Defaults and format annotations are not automatically materialized or enforced.

The SDK transport/session enter and exit in a dedicated owner task, so AnyIO
cancel scopes stay in the same task. The caller waits for that owner at exit,
including repeated cancellation. The SDK closes transport streams and reaps
the owned server process. Startup initialization/discovery also use owned
cancellable work, which settles before connection shutdown. Close the context only after its active runs settle;
sharing one connection does not transfer ownership to those runs.

Remote content/structuredContent become ToolResult.result data, never system
instructions. Error codes distinguish mcp_tool_error, mcp_timeout,
mcp_unavailable, and mcp_invalid_response. Calls are not retried: an interrupted
request may already have acted remotely. Returned feedback larger than 20,000
characters becomes a bounded text prefix with truncated=true. This limits model
feedback, not SDK transport allocations or server memory. It is not isolation
against a malicious server. HTTP, OAuth, resources/prompts, sampling, and remote
sandboxing are outside this slice.

The bundled examples/mcp_server.py is an offline fixture, including intentional
failure/disconnect tools. This direct tool check requires no model or API key:

```python
import asyncio
import sys
from pathlib import Path

from agent_harness.async_dispatch import execute_tool_call_async
from agent_harness.mcp_client import MCPStdioConfig, connect_mcp
from agent_harness.tool_registry import ToolContext


async def main() -> None:
    config = MCPStdioConfig(
        name="demo", command=sys.executable, args=["examples/mcp_server.py"],
    )
    async with connect_mcp(config) as tools:
        message = await execute_tool_call_async(
            call_id="example", name="mcp_demo_add", arguments_json='{"a": 2, "b": 3}',
            context=ToolContext(Path.cwd()), tool_registry=tools,
        )
        print(message["content"])


asyncio.run(main())
```

## Explicit Instruction Files

`load_instructions(workspace=..., base_prompt=..., paths=[...])` resolves selected
paths against the workspace. CLI `--instruction-file PATH` may be repeated.
Files must resolve inside the workspace, be unique, readable, nonblank UTF-8,
and fit an aggregate 65,536-byte budget. Symlink escapes are rejected. No
ancestor/home discovery, globbing, command evaluation, or reference expansion
occurs. Markdown references remain literal; any later read is an ordinary tool
operation subject to permissions and workspace rules.

The composed system text declares base-prompt precedence, followed by files in
caller order with later files taking precedence on conflicts. Each block names
its workspace-relative source. References are relative to that source file's
directory. This is instruction guidance, not a deterministic security boundary;
tool permissions remain enforced by code. Referenced content and tool results
are data. Loading happens once at CLI startup before client construction.
Changing instruction files changes the system prompt and prevents continuation
of a saved session whose system prompt differs.

## CLI Presentation and Lifecycle

The following commands make real model calls and are learner-run only:

```bash
agent-harness run "Inspect README.md" --async --instruction-file RULES.md
agent-harness chat --stream --session-file session.json
agent-harness run "Add 2 and 3 using the demo tool" --mcp-config server.json --tools mcp_demo_add
```

Tool selection is applied after MCP discovery; `--tools` with no names exposes
none. Local file instructions load in both sync and async modes. Async traces
share the existing lifecycle format; provisional text goes only to stdout.
Text preceding tools may also be displayed. A failed partial stream receives a
newline but is not committed or saved. Successful streamed text is not printed
again as the final answer. A summary still goes to stderr.

Within a turn, first SIGINT sets the cooperative signal; the second cancels the
owning turn task. Signal handlers restore on success/failure/cancellation. The
CLI waits for owned work before exiting 130. Chat retains completed history on
cooperative cancellation; /reset deletes the saved session, and only completed
runs are saved. During idle chat input no run is executing; input is synchronous.
The CLI closes its model, MCP context, and trace writer; runtime functions do
not close caller-owned shared clients.

## Verification

The foundation increment adds 39 offline tests: 5 native async, 8 instruction,
16 MCP schema/lifecycle/boundary, and 10 async CLI checks. The full suite has
590 tests. Real stdio subprocess checks exercise discovery, invocation, denied
calls, timeout, disconnect, cancellation reuse, repeated external cancellation,
and process reaping. Provider clients are mocked; no real model API is called.
On 2026-10-27, the suite passes with RuntimeWarning treated as an error, both in
the checkout and from the source archive against its rebuilt, independently
installed wheel. Four help commands run outside the checkout without credentials
or PYTHONPATH. All 37 installed packages pass dependency consistency checks.
Remote CI, live models, and external MCP servers have not been exercised.

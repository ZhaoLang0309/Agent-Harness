"""Own one local stdio MCP connection and expose a snapshot of its tools."""

import asyncio
import json
import re
import sys
import io
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import timedelta
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult
from pydantic import Field

from agent_harness.async_support import await_cleanup, await_cancellable
from agent_harness.error import ToolExecutionError
from agent_harness.json_schema import json_schema_arguments
from agent_harness.schema import JSONObject
from agent_harness.tool_registry import ToolArguments, ToolContext, ToolRegistry
from agent_harness.validation import FrozenModel, NonblankString


class MCPStdioConfig(FrozenModel):
    name: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,16}$")
    command: NonblankString
    args: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    cwd: Path | None = None
    timeout_seconds: float = Field(default=10.0, gt=0, allow_inf_nan=False)


def load_mcp_config(path: Path) -> MCPStdioConfig:
    """Resolve cwd against the config file, without shell or environment expansion."""
    source = path.expanduser().resolve(strict=True)
    with source.open("rb") as stream:
        data = stream.read(65_537)
    if len(data) > 65_536:
        raise ValueError("MCP config exceeds the byte limit.")
    config = MCPStdioConfig.model_validate_json(data)
    if config.cwd is not None:
        config = config.model_copy(update={"cwd": (source.parent / config.cwd).resolve(strict=True)})
    return config


@dataclass
class _ConnectionState:
    active: bool = False


def _bounded_result(result: CallToolResult) -> JSONObject:
    payload = {
        "content": [item.model_dump(mode="json", by_alias=True, exclude_none=True) for item in result.content],
        "structured_content": result.structuredContent,
    }
    serialized = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    if len(serialized) > 20_000:
        return {"text": serialized[:20_000], "truncated": True}
    return payload


async def _discover(
    session: ClientSession, config: MCPStdioConfig, registry: ToolRegistry, state: _ConnectionState,
) -> None:
    cursors: set[str] = set()
    cursor = None
    count = 0
    for _ in range(100):
        page = await session.list_tools(cursor=cursor)
        for remote in page.tools:
            count += 1
            name = f"mcp_{config.name}_{remote.name}"
            if count > 1_000 or re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", name) is None:
                raise ValueError("MCP tool count or exposed tool name exceeds supported limits.")
            schema = remote.inputSchema
            if len(json.dumps(schema)) > 65_536:
                raise ValueError("MCP tool schema exceeds the byte limit.")
            arguments_model = json_schema_arguments(schema)

            def make_handler(remote_name: str):
                async def invoke(context: ToolContext, arguments: ToolArguments) -> JSONObject:
                    if not state.active:
                        raise ToolExecutionError("mcp_unavailable", "MCP connection is closed.")
                    try:
                        result = await session.call_tool(remote_name, arguments.model_dump(mode="json"))
                    except McpError as error:
                        code = "mcp_timeout" if error.error.code == 408 else "mcp_unavailable"
                        raise ToolExecutionError(code, "MCP request failed; execution outcome may be unknown.") from error
                    except (BrokenResourceError, ClosedResourceError, EndOfStream, OSError) as error:
                        raise ToolExecutionError("mcp_unavailable", "MCP connection is unavailable.") from error
                    except (RuntimeError, ValueError) as error:
                        raise ToolExecutionError("mcp_invalid_response", "MCP tool returned an invalid response.") from error
                    try:
                        payload = _bounded_result(result)
                    except (TypeError, ValueError) as error:
                        raise ToolExecutionError("mcp_invalid_response", "MCP tool returned invalid JSON data.") from error
                    if result.isError:
                        raise ToolExecutionError("mcp_tool_error", json.dumps(payload, ensure_ascii=False))
                    return payload
                return invoke

            registry.register(
                name=name, description=remote.description or f"MCP tool: {remote.name}",
                arguments_model=arguments_model,
            )(make_handler(remote.name))
        cursor = page.nextCursor
        if cursor is None:
            return
        if cursor in cursors:
            raise ValueError("MCP discovery returned a repeated cursor.")
        cursors.add(cursor)
    raise ValueError("MCP discovery exceeded the page limit.")


@asynccontextmanager
async def connect_mcp(
    config: MCPStdioConfig, *, base_registry: ToolRegistry | None = None,
) -> AsyncGenerator[ToolRegistry, None]:
    """Yield a copied registry; enter and exit SDK cancel scopes in one owner task.

    Calls may run in other tasks. Parent cancellation never interrupts the SDK
    owner's scope exit. Connection shutdown waits for the SDK to reap its process.
    """
    config = config.model_copy(deep=True)
    registry = ToolRegistry() if base_registry is None else base_registry.select(
        [item["function"]["name"] for item in base_registry.api_tools()]
    )
    ready = asyncio.get_running_loop().create_future()
    stop = asyncio.Event()
    startup_cancel = Event()
    state = _ConnectionState()
    close_errors: list[Exception] = []

    async def own_connection():
        try:
            params = StdioServerParameters(
                command=config.command, args=config.args, env=config.env, cwd=config.cwd,
            )
            errlog = sys.stderr
            try:
                errlog.fileno()
            except (AttributeError, io.UnsupportedOperation):
                errlog = sys.__stderr__
            async with stdio_client(params, errlog=errlog) as (reader, writer):
                async with ClientSession(
                    reader, writer, read_timeout_seconds=timedelta(seconds=config.timeout_seconds),
                ) as session:
                    async def startup():
                        await session.initialize()
                        await _discover(session, config, registry, state)
                    await await_cancellable(startup, cancel_event=startup_cancel)
                    state.active = True
                    ready.set_result(registry)
                    await stop.wait()
        except Exception as error:
            if not ready.done():
                failure = ValueError("MCP connection or discovery failed.")
                failure.__cause__ = error
                ready.set_exception(failure)
            else:
                close_errors.append(error)
        finally:
            state.active = False

    owner = asyncio.create_task(own_connection(), name=f"mcp:{config.name}")
    primary: BaseException | None = None
    try:
        yield await asyncio.shield(ready)
    except BaseException as error:
        primary = error
        raise
    finally:
        state.active = False
        startup_cancel.set()
        stop.set()
        async def join_owner():
            await owner
        try:
            await await_cleanup(join_owner)
        finally:
            if ready.done() and not ready.cancelled():
                ready.exception()  # Also retrieve errors after repeated startup cancellation.
        if close_errors:
            if primary is not None:
                primary.add_note("MCP connection also failed during shutdown.")
            else:
                raise ValueError("MCP connection failed during shutdown.") from close_errors[0]

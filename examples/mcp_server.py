"""Offline stdio fixture: run with Python, never write logs to protocol stdout."""

import asyncio
import os

from mcp.server.fastmcp import FastMCP


server = FastMCP("Agent Harness offline fixture")


@server.tool()
def add(a: int, b: int) -> int:
    """Add two integers."""
    return a + b


@server.tool()
def fail() -> str:
    """Return an intentional tool error for offline recovery checks."""
    raise ValueError("Intentional fixture failure")


@server.tool()
async def wait(seconds: float) -> str:
    """Wait for a bounded duration in an offline cancellation test."""
    await asyncio.sleep(min(max(seconds, 0), 30))
    return "Finished"


@server.tool()
def process_id() -> dict[str, int]:
    """Identify this owned fixture process for offline cleanup assertions."""
    return {"pid": os.getpid()}


@server.tool()
def disconnect() -> str:
    """Terminate only this fixture process for offline disconnect checks."""
    os._exit(0)


if __name__ == "__main__":
    server.run(transport="stdio")

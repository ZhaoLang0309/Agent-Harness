"""Launch a single-process, authenticated loopback UI."""

import argparse
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the local Agent Harness browser UI.")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".local/state/agent-harness/ui")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--demo", action="store_true", help="Explicit offline scripted demo; no model API.")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    try:
        import uvicorn
        from agent_harness.web.app import create_app
        from agent_harness.web.controller import UIController
    except ImportError:
        parser.error("UI dependencies are missing. Install agent-harness[ui].")
    workspace = args.workspace.resolve()
    if not workspace.is_dir():
        parser.error("Workspace must be an existing directory.")
    load_dotenv(workspace / ".env", override=False)
    if not args.demo and not os.getenv("DEEPSEEK_API_KEY", "").strip():
        parser.error("Set DEEPSEEK_API_KEY in the backend environment or workspace .env; use --demo for offline UI testing.")

    from agent_harness.providers.async_deepseek import AsyncDeepSeekModel
    from agent_harness.tool_registry import discover_tools, registry
    from agent_harness.web.demo import DemoModel

    @asynccontextmanager
    async def models():
        if args.demo:
            yield DemoModel()
        else:
            async with AsyncDeepSeekModel() as model:
                yield model

    discover_tools()
    try:
        controller = UIController(workspace=workspace, data_dir=args.data_dir, model_factory=models,
                                  registry=registry, stream=not args.demo)
    except OSError:
        parser.error("Cannot open the UI state directory. Choose a writable --data-dir.")
    token = secrets.token_urlsafe(32)
    print(f"Agent Harness — {'OFFLINE DEMO' if args.demo else 'live provider configured'}", flush=True)
    print(f"Workspace: {workspace}", flush=True)
    print(f"Open http://127.0.0.1:{args.port}/#token={token}", flush=True)
    uvicorn.run(create_app(controller, token=token, mode="demo" if args.demo else "live"),
                host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

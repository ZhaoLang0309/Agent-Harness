"""Launch a single-process, authenticated loopback UI."""

import argparse
import os
import platform
import secrets
from contextlib import asynccontextmanager, ExitStack
from pathlib import Path

from dotenv import load_dotenv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the local Agent Harness browser UI.")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".local/state/agent-harness/ui")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--demo", action="store_true", help="Explicit offline scripted demo; no model API.")
    parser.add_argument("--knowledge", type=Path, help="Local knowledge manifest; enables read-only grounded answers.")
    parser.add_argument("--rag-models", type=Path, help="Prepared MLX model root; enables the full local RAG pipeline.")
    parser.add_argument("--index-dir", type=Path, help="Persistent Chroma directory (defaults to DATA_DIR/indexes).")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    if args.rag_models is not None and args.knowledge is None:
        parser.error("--rag-models requires --knowledge.")
    if args.index_dir is not None and args.rag_models is None:
        parser.error("--index-dir requires --rag-models.")
    if args.rag_models is not None and (platform.system() != "Darwin" or platform.machine() != "arm64"):
        parser.error("--rag-models requires Apple Silicon macOS; lexical --knowledge mode is portable.")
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
    with ExitStack() as resources:
        return serve(args, workspace, models, registry, create_app, UIController, uvicorn, resources)


def serve(args, workspace, models, registry, create_app, UIController, uvicorn, resources):
    knowledge = None
    if args.knowledge is not None:
        try:
            from agent_harness.rag.sources import load_corpus
            from agent_harness.rag.retrieval import LocalKnowledge
            corpus = load_corpus(args.knowledge)
            if args.rag_models is not None:
                from agent_harness.rag.local import local_pipeline
                knowledge = resources.enter_context(local_pipeline(corpus, args.rag_models,
                    args.index_dir or args.data_dir / "indexes"))
            else:
                knowledge = LocalKnowledge(corpus)
        except ImportError:
            raise SystemExit("Knowledge dependencies are missing. Install agent-harness[ui,rag,rag-mlx] for MLX mode.")
        except (OSError, ValueError) as error:
            raise SystemExit(f"Cannot initialize local knowledge: {error}") from None
    try:
        controller = UIController(workspace=workspace, data_dir=args.data_dir, model_factory=models,
                                  registry=registry, stream=not args.demo, knowledge=knowledge,
                                  structured_answers=args.rag_models is not None)
    except OSError:
        raise SystemExit("Cannot open the UI state directory. Choose a writable --data-dir.") from None
    token = secrets.token_urlsafe(32)
    print(f"Agent Harness — {'OFFLINE DEMO' if args.demo else 'live provider configured'}", flush=True)
    print(f"Workspace: {workspace}", flush=True)
    print(f"Open http://127.0.0.1:{args.port}/#token={token}", flush=True)
    uvicorn.run(create_app(controller, token=token, mode="demo" if args.demo else "live"),
                host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

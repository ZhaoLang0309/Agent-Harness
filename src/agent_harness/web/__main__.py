"""Launch a single-process, authenticated loopback UI."""

import argparse
from dataclasses import replace
from hashlib import sha256
import json
import os
import platform
import secrets
import signal
import socket
import sqlite3
from shutil import which
from importlib.util import find_spec
from contextlib import asynccontextmanager, contextmanager, ExitStack
from pathlib import Path

from dotenv import load_dotenv


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the local Agent Harness browser UI.")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--data-dir", type=Path, default=Path.home() / ".local/state/agent-harness/ui")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--demo", action="store_true", help="Explicit offline scripted demo; no model API.")
    parser.add_argument("--knowledge", type=Path, help="Local knowledge manifest; enables read-only grounded answers.")
    parser.add_argument("--service-catalog", type=Path, help="Enable service routing with a local catalog.")
    parser.add_argument("--demo-hosting-records", type=Path, help="Enable read-only simulated hosting status with local fixture records.")
    parser.add_argument("--demo-vpn-records", type=Path, help="Enable read-only VPN incidents with local fixture records.")
    parser.add_argument("--demo-hosting-drafts", type=Path, help="Enable confirmed submissions for preloaded simulated drafts.")
    parser.add_argument("--demo-hosting-handoffs", type=Path, help="Enable simulated hosting handoff with shared record grants.")
    parser.add_argument("--demo-employee", help="Bind this loopback demo to a preloaded employee ID.")
    parser.add_argument("--rag-models", type=Path, help="Prepared MLX model root; enables the full local RAG pipeline.")
    parser.add_argument("--index-dir", type=Path, help="Persistent Chroma directory (defaults to DATA_DIR/indexes).")
    parser.add_argument("--reranker", choices=("mlx", "bge"), help=argparse.SUPPRESS)
    parser.add_argument("--bge-model", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--llama-server", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("Port must be between 0 and 65535.")
    if args.service_catalog is not None and args.knowledge is None:
        parser.error("--service-catalog requires --knowledge.")
    if args.demo_hosting_records is not None and (not args.demo or args.service_catalog is None):
        parser.error("--demo-hosting-records requires --demo and --service-catalog.")
    if args.demo_vpn_records is not None and (not args.demo or args.service_catalog is None):
        parser.error("--demo-vpn-records requires --demo and --service-catalog.")
    if args.demo_hosting_drafts is not None and (not args.demo or args.service_catalog is None):
        parser.error("--demo-hosting-drafts requires --demo and --service-catalog.")
    if args.demo_hosting_handoffs is not None:
        if not args.demo or args.service_catalog is None or args.demo_employee is None:
            parser.error("--demo-hosting-handoffs requires --demo, --service-catalog and --demo-employee.")
        if args.demo_hosting_records is not None:
            parser.error("The handoff fixture supplies the hosting records for this demo.")
    elif args.demo_employee is not None:
        parser.error("--demo-employee requires --demo-hosting-handoffs.")
    if args.rag_models is not None and args.knowledge is None:
        parser.error("--rag-models requires --knowledge.")
    if args.index_dir is not None and args.rag_models is None:
        parser.error("--index-dir requires --rag-models.")
    if args.rag_models is not None and (platform.system() != "Darwin" or platform.machine() != "arm64"):
        parser.error("--rag-models requires Apple Silicon macOS; lexical --knowledge mode is portable.")
    if args.rag_models is not None and args.reranker is None:
        args.reranker = "bge"
    if args.reranker == "bge":
        from agent_harness.rag.artifacts import BGE_FILENAME

        if args.rag_models is None:
            parser.error("--reranker bge requires --rag-models.")
        if args.bge_model is None:
            args.bge_model = args.rag_models / BGE_FILENAME
        if args.llama_server is None:
            executable = which("llama-server")
            if executable is None:
                parser.error("Full local RAG requires llama-server. Run: brew install llama.cpp")
            args.llama_server = Path(executable)
    elif args.bge_model is not None or args.llama_server is not None:
        parser.error("--bge-model and --llama-server require --reranker bge.")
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

    from agent_harness.providers.async_deepseek import AsyncDeepSeekModel, DEFAULT_DEEPSEEK_MODEL
    from agent_harness.tool_registry import discover_tools, registry
    from agent_harness.web.demo import DemoModel
    from agent_harness.web.model_setup import ModelSetup

    model_setup = None if args.demo else ModelSetup(
        args.data_dir, external_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
        model=os.getenv("DEEPSEEK_MODEL") or DEFAULT_DEEPSEEK_MODEL,
    )

    @asynccontextmanager
    async def models(*, json_output=args.knowledge is not None):
        if args.demo:
            yield DemoModel()
        else:
            async with AsyncDeepSeekModel(api_key=model_setup.api_key, model=model_setup.model,
                                         json_output=json_output) as model:
                yield model

    discover_tools()
    with ExitStack() as resources:
        if args.reranker == "bge" or args.knowledge is None:
            # Uvicorn re-raises SIGTERM after its graceful shutdown. Unwind
            # the composition stack before exiting so it can reap the child.
            previous = signal.signal(signal.SIGTERM, _exit_on_termination)
            resources.callback(signal.signal, signal.SIGTERM, previous)
        return serve(args, workspace, models, registry, create_app, UIController, uvicorn, resources, model_setup)


def _exit_on_termination(signum, _frame):
    raise SystemExit(128 + signum)

def _document_library(workspace, data_dir, resources, *, demo):
    from agent_harness.rag.model_download import model_artifacts, size_matches
    from agent_harness.web.document_library import DocumentLibrary
    from agent_harness.web.hybrid_setup import HybridSetup

    scope = sha256(str(workspace).encode()).hexdigest()[:24]
    path = data_dir / scope / "document.json"
    library = DocumentLibrary(path, scope)
    if demo:
        return library, None

    root = data_dir / "models" / "mlx"
    artifacts = model_artifacts(root)
    index_identity = "mlx-upload-v1:" + sha256("".join(item.digest for item in artifacts).encode()).hexdigest()
    blockers = []
    executable = which("llama-server")
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        blockers.append("Hybrid retrieval requires Apple Silicon macOS.")
    else:
        homebrew_llama = Path("/opt/homebrew/bin/llama-server")
        if executable is None and os.access(homebrew_llama, os.X_OK) and homebrew_llama.is_file():
            executable = str(homebrew_llama)
        if executable is None:
            blockers.append("Install llama.cpp, then restart Agent Harness.")
        if any(find_spec(name) is None for name in ("mlx", "mlx_embeddings", "chromadb")):
            blockers.append("Install the rag and rag-mlx extras, then restart Agent Harness.")

    def make_runtime(model_root, reranker_path):
        @contextmanager
        def runtime():
            from agent_harness.rag.llama_reranker import local_bge_reranker
            from agent_harness.rag.local import local_pipeline_builder

            with ExitStack() as startup:
                reranker = startup.enter_context(local_bge_reranker(Path(executable), reranker_path))
                yield startup.enter_context(local_pipeline_builder(
                    model_root, data_dir / "indexes", reranker=reranker))

        return runtime

    setup = HybridSetup(root, blockers=blockers, artifacts=artifacts, index_identity=index_identity,
                        runtime=None if blockers else make_runtime(root, artifacts[-1].path))
    if not blockers:
        prior = workspace / ".local-knowledge"
        for model_root in (root, prior / "models" / "mlx"):
            installed = model_artifacts(model_root)
            if model_root != root and not size_matches(installed[-1]):
                installed[-1] = replace(installed[-1], path=prior / "llama-rerank" / installed[-1].path.name.lower())
            if all(size_matches(item) for item in installed):
                runtime = make_runtime(model_root, installed[-1].path)
                build = None

                def lazy_build(corpus):
                    nonlocal build
                    if build is None:
                        build = resources.enter_context(runtime())
                    return build(corpus)

                library = DocumentLibrary(path, scope, build=lazy_build, backend="hybrid",
                                          index_identity=index_identity)
                break
    return library, setup


def serve(args, workspace, models, registry, create_app, UIController, uvicorn, resources, model_setup):
    knowledge = catalog = None
    if args.knowledge is not None:
        try:
            from agent_harness.rag.sources import load_corpus
            from agent_harness.rag.retrieval import LocalKnowledge
            from agent_harness.rag.versioned import VersionedKnowledge

            manifest = args.knowledge.resolve()
            build_pipeline = LocalKnowledge
            index_identity = "bm25-v1"
            if args.rag_models is not None:
                from agent_harness.rag.artifacts import model_manifest
                from agent_harness.rag.local import local_pipeline_builder

                index_identity = "mlx-hybrid-v1:" + sha256(
                    json.dumps(model_manifest(), sort_keys=True).encode()).hexdigest()
                reranker = None
                if args.reranker == "bge":
                    from agent_harness.rag.artifacts import BGE_SHA256
                    from agent_harness.rag.llama_reranker import local_bge_reranker

                    reranker = resources.enter_context(local_bge_reranker(args.llama_server, args.bge_model))
                    index_identity += ":bge:" + BGE_SHA256
                build_pipeline = resources.enter_context(local_pipeline_builder(
                    args.rag_models, args.index_dir or args.data_dir / "indexes", reranker=reranker))

            def build():
                return build_pipeline(load_corpus(manifest))

            knowledge = VersionedKnowledge(sha256(str(manifest).encode()).hexdigest(), build(), build=build, index_identity=index_identity)
        except ImportError:
            raise SystemExit("Knowledge dependencies are missing. Install agent-harness[ui,rag,rag-mlx] for MLX mode.")
        except (OSError, ValueError) as error:
            raise SystemExit(f"Cannot initialize local knowledge: {error}") from None
    if args.service_catalog is not None:
        from agent_harness.service_routing import load_catalog

        try:
            available = {unit.source_id for unit in knowledge.acquire_snapshot().knowledge.corpus.evidence}
            catalog = load_catalog(args.service_catalog, available)
        except (OSError, ValueError) as error:
            raise SystemExit(f"Cannot initialize service catalog: {error}") from None
    hosting_lookup = None
    hosting_submission = None
    hosting_handoffs = None
    service_readers = {}
    if args.demo_hosting_records is not None:
        from agent_harness.business_lookup import SimulatedHostingLookup

        if not any(service.id == "hosting" for service in catalog.services):
            raise SystemExit("Hosting lookup requires the hosting service catalog entry.")
        try:
            hosting_lookup = SimulatedHostingLookup.from_file(args.demo_hosting_records)
        except (OSError, ValueError):
            raise SystemExit("Cannot load simulated hosting records.") from None
    if args.demo_hosting_handoffs is not None:
        from agent_harness.hosting_handoff import HostingHandoffs

        if not any(service.id == "hosting" for service in catalog.services):
            raise SystemExit("Hosting handoff requires the hosting service catalog entry.")
        scope = sha256(str(workspace).encode()).hexdigest()[:24]
        try:
            hosting_handoffs = HostingHandoffs.from_file(args.data_dir / "handoff-authority" / scope,
                                                        args.demo_hosting_handoffs)
        except (OSError, ValueError, sqlite3.Error):
            raise SystemExit("Cannot load simulated hosting handoff records.") from None
        if not hosting_handoffs.has_employee(args.demo_employee):
            raise SystemExit("Unknown demo employee.")
        hosting_lookup = hosting_handoffs
    if args.demo_hosting_drafts is not None:
        from agent_harness.hosting_submission import SimulatedHostingSubmission

        if not any(service.id == "hosting" for service in catalog.services):
            raise SystemExit("Hosting submission requires the hosting service catalog entry.")
        try:
            args.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            hosting_submission = SimulatedHostingSubmission.from_file(args.data_dir, args.demo_hosting_drafts,
                                                                      fallback=hosting_lookup, handoffs=hosting_handoffs)
            if hosting_handoffs is None:
                hosting_lookup = hosting_submission
        except (OSError, ValueError, sqlite3.Error):
            raise SystemExit("Cannot load simulated hosting drafts.") from None
    if args.demo_vpn_records is not None:
        from agent_harness.service_reads import ServiceReader, SimulatedVPNLookup

        if not any(service.id == "vpn" and service.read is not None for service in catalog.services):
            raise SystemExit("VPN lookup requires a VPN read definition in the catalog.")
        try:
            vpn = SimulatedVPNLookup.from_file(args.demo_vpn_records)
        except (OSError, ValueError):
            raise SystemExit("Cannot load simulated VPN incidents.") from None
        service_readers["vpn"] = ServiceReader(vpn.lookup)
    documents, hybrid = (_document_library(workspace, args.data_dir, resources, demo=args.demo)
                         if args.knowledge is None else (None, None))
    try:
        controller = UIController(workspace=workspace, data_dir=args.data_dir, model_factory=models,
                                  registry=registry, stream=not args.demo, knowledge=knowledge, service_catalog=catalog,
                                  hosting_lookup=hosting_lookup,
                                  hosting_submission=hosting_submission,
                                  hosting_handoffs=hosting_handoffs,
                                  service_readers=service_readers, documents=documents, hybrid=hybrid,
                                  knowledge_model_factory=lambda: models(json_output=True),
                                  principal=args.demo_employee or (
                                      "demo-teaching-clerk" if hosting_lookup or service_readers else "local-user"))
    except (OSError, sqlite3.Error):
        raise SystemExit("Cannot open the UI state directory. Choose a writable --data-dir.") from None
    token = secrets.token_urlsafe(32)
    print(f"Agent Harness — {'OFFLINE DEMO' if args.demo else 'local Web UI'}", flush=True)
    print(f"Workspace: {workspace}", flush=True)
    app = create_app(controller, token=token, mode="demo" if args.demo else "live", model_setup=model_setup)
    options = dict(host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False)
    if args.port == 0:
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            print(f"Open http://127.0.0.1:{listener.getsockname()[1]}/#token={token}", flush=True)
            uvicorn.Server(uvicorn.Config(app, **options)).run(sockets=[listener])
    else:
        print(f"Open http://127.0.0.1:{args.port}/#token={token}", flush=True)
        uvicorn.run(app, **options)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

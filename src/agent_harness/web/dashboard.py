"""Serve a versioned presentation snapshot; never create an Agent or model."""

import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import secrets

from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from agent_harness.web.boundary import protect_local_app


def load_snapshot(path: Path | None = None) -> dict:
    path = path or Path(__file__).parent / "static/dashboard.json"
    if path.stat().st_size > 2_000_000:
        raise ValueError("Dashboard snapshot is too large.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1 or not re.fullmatch(r"[0-9a-f]{40}", data.get("revision", "")):
        raise ValueError("A version-1 snapshot with a full Git revision is required.")
    modules = data["modules"]
    identifiers = {m["id"] for m in modules}
    if len(identifiers) != len(modules) or any(m["status"] not in {"implemented", "development", "planned"} for m in modules):
        raise ValueError("Module IDs or statuses are invalid.")
    for flow in data["flows"]:
        if not flow["steps"] or any(s["module"] not in identifiers for s in flow["steps"]):
            raise ValueError("Flow references an unknown module.")
    return data


def stamp_snapshot(data: dict, revision: str, committed_files: set[str], prepared: str) -> dict:
    """Publish declared delivery readiness against an immutable Git tree."""
    result = deepcopy(data)
    result["revision"], result["prepared"] = revision, prepared
    result["evidence"].setdefault("baseline_test_revision", data["revision"])
    for module in result["modules"]:
        if module["readiness"] == "planned":
            module["status"] = "planned"
        else:
            if not module["sources"]:
                raise ValueError("Delivery-ready modules must declare implementation files.")
            module["status"] = "implemented" if set(module["sources"]) <= committed_files else "development"
    # Recorded test/effectiveness evidence is never promoted by the presence of code.
    return result


def create_dashboard(*, token: str, snapshot: Path | None = None):
    # Read once: a page refresh must never scan the workspace or execute Git.
    data = load_snapshot(snapshot)
    directory = Path(__file__).parent / "static"

    async def assets(request):
        name = request.path_params.get("asset", "dashboard.html")
        types = {"dashboard.html": "text/html", "dashboard.js": "text/javascript", "dashboard.css": "text/css"}
        if name not in types:
            return Response(status_code=404)
        return Response((directory / name).read_bytes(), media_type=types[name])

    async def content(request):
        return JSONResponse(deepcopy(data))

    app = Starlette(routes=[Route("/", assets), Route("/static/{asset}", assets), Route("/api/dashboard", content)])
    protect_local_app(app, token)
    return app


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--snapshot", type=Path, help="Explicit versioned showcase JSON; no runtime discovery.")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Port must be between 1 and 65535.")
    try:
        token = secrets.token_urlsafe(32)
        app = create_dashboard(token=token, snapshot=args.snapshot)
    except (OSError, ValueError, KeyError) as error:
        parser.error(f"Cannot read dashboard snapshot: {error}")
    import uvicorn
    print(f"Read-only Agent Harness showcase: http://127.0.0.1:{args.port}/#token={token}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False, proxy_headers=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

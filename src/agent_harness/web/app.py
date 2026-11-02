"""Loopback-only ASGI transport; it never owns a second execution loop."""

from contextlib import asynccontextmanager
from pathlib import Path

from pydantic import Field, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from agent_harness.validation import NonblankString, StrictModel
from agent_harness.web.controller import UIController, UIError
from agent_harness.web.boundary import protect_local_app


class PromptRequest(StrictModel):
    prompt: NonblankString = Field(max_length=12000)


class ApprovalRequest(StrictModel):
    approval_id: NonblankString = Field(max_length=64)
    allowed: bool


async def body(request: Request, model: type[StrictModel]) -> StrictModel:
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 65536:
            raise UIError("Request body is too large.", 413)
        chunks.append(chunk)
    try:
        return model.model_validate_json(b"".join(chunks))
    except ValidationError:
        raise UIError("Invalid request fields.", 400) from None


def create_app(controller: UIController, *, token: str, mode: str = "live") -> Starlette:
    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            await controller.close()

    async def assets(request):
        name = request.path_params.get("asset", "index.html")
        types = {"index.html": "text/html", "app.js": "text/javascript", "style.css": "text/css",
                 "message-renderer.js": "text/javascript", "marked.umd.js": "text/javascript"}
        if name not in types:
            return Response(status_code=404)
        return Response((Path(__file__).parent / "static" / name).read_bytes(), media_type=types[name])

    async def state(request):
        return JSONResponse({"workspace": str(controller.workspace), "mode": mode,
                             "knowledge": None if controller.knowledge is None else {
                                 "units": len(controller.knowledge.corpus.evidence),
                                 "fingerprint": controller.knowledge.corpus.fingerprint},
                             "sessions": controller.sessions(),
                             "active": controller.active(),
                             "unreadable_sessions": controller.unreadable_sessions})

    async def sessions(request):
        if request.method == "POST":
            return JSONResponse(controller.create_session(), status_code=201)
        return JSONResponse(controller.session(request.path_params["session_id"]))

    async def start(request):
        data = await body(request, PromptRequest)
        run = controller.start(request.path_params["session_id"], data.prompt)
        return JSONResponse({"id": run.id}, status_code=202)

    async def control(request):
        run_id = request.path_params["run_id"]
        if request.path_params["action"] == "cancel":
            controller.cancel(run_id)
        elif request.path_params["action"] == "approve":
            data = await body(request, ApprovalRequest)
            controller.approve(run_id, data.approval_id, data.allowed)
        else:
            raise UIError("Unknown operation.", 404)
        return JSONResponse({"ok": True})

    async def error(request, exc: UIError):
        return JSONResponse({"error": str(exc)}, status_code=exc.status)

    app = Starlette(lifespan=lifespan, exception_handlers={UIError: error}, routes=[
        Route("/", assets), Route("/static/{asset}", assets),
        Route("/api/state", state), Route("/api/sessions", sessions, methods=["POST"]),
        Route("/api/sessions/{session_id}", sessions),
        Route("/api/sessions/{session_id}/runs", start, methods=["POST"]),
        Route("/api/runs/{run_id}/{action}", control, methods=["POST"]),
    ])

    protect_local_app(app, token)
    return app

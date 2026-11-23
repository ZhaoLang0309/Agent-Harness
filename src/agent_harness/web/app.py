"""Loopback-only ASGI transport; it never owns a second execution loop."""

from contextlib import asynccontextmanager
from pathlib import Path
import sqlite3
from uuid import UUID
from typing import Literal

from pydantic import Field, ValidationError
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from agent_harness.hosting_handoff import HandoffConflict, HandoffDecision, HandoffDenied, HandoffNotFound, ShortNote
from agent_harness.rag.conversation import KnowledgeMode
from agent_harness.validation import NonblankString, StrictModel
from agent_harness.web.controller import UIController, UIError
from agent_harness.web.boundary import protect_local_app
from agent_harness.web.preferences import PreferenceConflict, ProcedureFormat
from agent_harness.memory.experience import dependency_versions, load_source
from agent_harness.memory.store import ExperienceConflict


class PromptRequest(StrictModel):
    prompt: NonblankString = Field(max_length=12000)
    knowledge_mode: KnowledgeMode = "auto"


class ApprovalRequest(StrictModel):
    approval_id: NonblankString = Field(max_length=64)
    allowed: bool


class HandoffConfirmation(StrictModel):
    preview_id: str = Field(pattern=r"^[0-9a-f]{32}$")


class HandoffReply(StrictModel):
    decision: HandoffDecision
    reason: ShortNote | None = None


class PreferenceChange(StrictModel):
    procedure_format: ProcedureFormat | None
    revision: int = Field(ge=0)
    operation_id: UUID


class ExperienceAction(StrictModel):
    action: Literal["extract", "revalidate", "stop", "delete", "cancel"]
    revision: int | None = Field(default=None, ge=1)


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
                 "message-renderer.js": "text/javascript", "knowledge-view.js": "text/javascript", "marked.umd.js": "text/javascript",
                 "experiences.js": "text/javascript"}
        if name not in types:
            return Response(status_code=404)
        return Response((Path(__file__).parent / "static" / name).read_bytes(), media_type=types[name])

    async def state(request):
        source = controller.knowledge
        snapshot = source.acquire_snapshot() if source is not None else None
        return JSONResponse({"workspace": str(controller.workspace), "mode": mode,
                             "knowledge": None if snapshot is None else {
                                 "units": len(snapshot.knowledge.corpus.evidence),
                                 "fingerprint": snapshot.revision, "can_publish": source.can_publish and not controller.read_only},
                             "sessions": controller.sessions(),
                             "active": controller.active(),
                             "experience_processing": controller.learner.running,
                             "hosting_handoffs": controller.hosting_handoffs is not None and not controller.read_only,
                             "read_only": controller.read_only,
                             "unreadable_sessions": controller.unreadable_sessions})

    async def sessions(request):
        if request.method == "POST":
            return JSONResponse(controller.create_session(), status_code=201)
        return JSONResponse(controller.session(request.path_params["session_id"]))

    async def start(request):
        data = await body(request, PromptRequest)
        run = controller.start(request.path_params["session_id"], data.prompt, data.knowledge_mode)
        return JSONResponse({"id": run.id}, status_code=202)

    async def publish(request):
        return JSONResponse({"revision": await controller.publish_knowledge()})

    async def decide_hosting_submission(request):
        data = await body(request, ApprovalRequest)
        try:
            result = await controller.decide_hosting_submission(request.path_params["session_id"],
                                                                data.approval_id, data.allowed)
        except (OSError, sqlite3.Error, ValueError):
            raise UIError("Submission state is unavailable. Check the receipt before retrying.", 503) from None
        return JSONResponse(result)

    def handoff_response(operation, *args):
        try:
            return JSONResponse(operation(*args))
        except HandoffNotFound:
            raise UIError("Handoff not found.", 404) from None
        except HandoffDenied:
            raise UIError("Current permissions do not allow this handoff.", 403) from None
        except HandoffConflict:
            raise UIError("The handoff or current responsibility has changed.", 409) from None
        except (OSError, sqlite3.Error, ValueError):
            raise UIError("Handoff state is unavailable. Try again later.", 503) from None

    async def handoffs(request):
        return handoff_response(controller.list_hosting_handoffs)

    async def confirm_hosting_handoff(request):
        data = await body(request, HandoffConfirmation)
        return handoff_response(controller.confirm_hosting_handoff, request.path_params["session_id"], data.preview_id)

    async def decide_hosting_handoff(request):
        data = await body(request, HandoffReply)
        return handoff_response(controller.decide_hosting_handoff, request.path_params["handoff_id"],
                                data.decision, data.reason)

    async def preferences(request):
        try:
            if request.method == "GET":
                result = controller.preferences.read()
            else:
                data = await body(request, PreferenceChange)
                result = controller.preferences.change(
                    value=data.procedure_format, revision=data.revision,
                    operation=str(data.operation_id), origin="management")
            return JSONResponse(result.model_dump())
        except PreferenceConflict as error:
            raise UIError(str(error)) from None
        except (OSError, sqlite3.Error):
            raise UIError("Preferences are unavailable. Check local storage.", 503) from None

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

    async def stop_run(request):
        controller.cancel(request.path_params["run_id"])
        return JSONResponse({"ok": True})

    async def experiences(request):
        try:
            if request.method == "GET":
                record = controller.experiences.invalidate_dependencies(dependency_versions())
                return JSONResponse({"record": record, "job": controller.learner.status})
            data = await body(request, ExperienceAction)
            if data.action in {"extract", "revalidate"}:
                if data.action == "revalidate" and data.revision is None:
                    raise UIError("A current revision is required.", 400)
                result = controller.start_learning(revision=data.revision if data.action == "revalidate" else None)
            elif data.action == "cancel":
                controller.learner.cancel()
                result = {"status": "stopping"}
            else:
                if data.revision is None:
                    raise UIError("A current revision is required.", 400)
                result = controller.experiences.transition(
                    revision=data.revision, state="deleted" if data.action == "delete" else "inactive",
                    reason="Deleted by user." if data.action == "delete" else "Stopped by user.")
            return JSONResponse(result)
        except ExperienceConflict as error:
            raise UIError(str(error)) from None
        except (OSError, sqlite3.Error, ValueError):
            raise UIError("Experience processing is unavailable. Check source integrity and local storage.", 503) from None

    async def experience_source(request):
        try:
            return JSONResponse(load_source())
        except (OSError, ValueError):
            raise UIError("The fixed source is unavailable or modified.", 503) from None

    async def error(request, exc: UIError):
        return JSONResponse({"error": str(exc)}, status_code=exc.status)

    routes = [
        Route("/", assets), Route("/static/{asset}", assets),
        Route("/api/state", state), Route("/api/sessions", sessions, methods=["POST"]),
        Route("/api/sessions/{session_id}", sessions),
        Route("/api/sessions/{session_id}/runs", start, methods=["POST"]),
    ]
    if controller.read_only:
        routes.append(Route("/api/runs/{run_id}/cancel", stop_run, methods=["POST"]))
    else:
        routes.extend([
            Route("/api/sessions/{session_id}/hosting-confirmation", decide_hosting_submission, methods=["POST"]),
            Route("/api/sessions/{session_id}/handoff-confirmation", confirm_hosting_handoff, methods=["POST"]),
            Route("/api/hosting-handoffs", handoffs),
            Route("/api/hosting-handoffs/{handoff_id}/decision", decide_hosting_handoff, methods=["POST"]),
            Route("/api/knowledge/publish", publish, methods=["POST"]),
            Route("/api/preferences", preferences, methods=["GET", "POST"]),
            Route("/api/experiences", experiences, methods=["GET", "POST"]),
            Route("/api/experiences/source", experience_source),
            Route("/api/runs/{run_id}/{action}", control, methods=["POST"]),
        ])
    app = Starlette(lifespan=lifespan, exception_handlers={UIError: error}, routes=routes)

    protect_local_app(app, token)
    return app

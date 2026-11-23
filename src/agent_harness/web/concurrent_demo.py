"""One loopback ASGI host for the separately authenticated read-only demo."""

import asyncio
from contextlib import asynccontextmanager
import secrets

from starlette.applications import Starlette
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from agent_harness.web.admission import RunAdmission
from agent_harness.web.app import create_app
from agent_harness.web.controller import UIController


def create_concurrent_app(controllers: dict[str, UIController], admission: RunAdmission) -> ASGIApp:
    if not controllers or not all(controllers):
        raise ValueError("The demo requires nonempty principal tokens.")
    if (len({controller.principal for controller in controllers.values()}) != len(controllers)
            or any(not controller.read_only or controller.admission is not admission
                   for controller in controllers.values())):
        raise ValueError("Each principal requires its own read-only controller and the shared admission.")

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            admission.close()
            await asyncio.gather(*(controller.close() for controller in controllers.values()))

    lifecycle = Starlette(lifespan=lifespan)
    apps = [(f"Bearer {token}".encode(), create_app(controller, token=token, mode="demo"))
            for token, controller in controllers.items()]
    default = apps[0][1]

    async def dispatch(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await lifecycle(scope, receive, send)
            return
        header = Headers(scope=scope).get("authorization", "").encode()
        selected = next((app for token, app in apps if secrets.compare_digest(token, header)), default)
        await selected(scope, receive, send)

    return dispatch

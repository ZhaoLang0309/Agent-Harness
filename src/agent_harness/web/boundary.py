"""Shared loopback and bearer-token boundary for the two local web surfaces."""

import secrets

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


def protect_local_app(app, token: str) -> None:
    async def boundary(request, call_next):
        if request.url.hostname not in {"127.0.0.1", "localhost", "::1"}:
            response = JSONResponse({"error": "Only loopback hosts are supported."}, status_code=403)
        elif request.url.path.startswith("/api/"):
            expected_origin = f"{request.url.scheme}://{request.headers['host']}"
            if request.headers.get("origin") not in {None, expected_origin}:
                response = JSONResponse({"error": "Foreign origin rejected."}, status_code=403)
            elif not secrets.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()):
                response = JSONResponse({"error": "Open the local launch URL to connect."}, status_code=401)
            else:
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers.update({
            "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        })
        return response
    app.add_middleware(BaseHTTPMiddleware, dispatch=boundary)

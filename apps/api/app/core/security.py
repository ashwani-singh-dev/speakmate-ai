"""HTTP security boundaries for a local-first service.

Localhost is not treated as a complete security boundary:

* `TrustedHostMiddleware` rejects unexpected Host headers (DNS rebinding).
* CORS is restricted to the configured web origins.
* State-changing requests must carry the `X-SpeakMate-Client` header. Browsers
  cannot send a custom header cross-origin without a CORS preflight, which our
  CORS policy refuses for foreign origins, so cross-site form posts are blocked.
* WebSocket upgrades are checked against the same origin allow-list, since
  browsers do not apply CORS to WebSockets.
* Request bodies are capped.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.config import Settings

CLIENT_HEADER = "X-SpeakMate-Client"
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def origin_allowed(origin: str | None, settings: Settings) -> bool:
    """WebSocket/state-change origin check. Missing origin = non-browser client."""
    if origin is None:
        return True
    return origin in settings.cors_origins


def install_security(app: FastAPI, settings: Settings) -> None:
    @app.middleware("http")
    async def _guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        if request.method not in _SAFE_METHODS:
            origin = request.headers.get("origin")
            if not origin_allowed(origin, settings):
                return _deny("origin_not_allowed", "This origin is not allowed to change SpeakMate data.")
            if request.headers.get(CLIENT_HEADER) is None:
                return _deny(
                    "missing_client_header",
                    f"State-changing requests must include the {CLIENT_HEADER} header.",
                )
            length = request.headers.get("content-length")
            if length is not None and length.isdigit() and int(length) > settings.max_request_body_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"error": {"code": "payload_too_large", "message": "Request body is too large."}},
                )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", CLIENT_HEADER],
        max_age=600,
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)


def _deny(code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=403, content={"error": {"code": code, "message": message}})

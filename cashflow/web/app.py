"""FastAPI app: pages (behind login), /static and REST API; the lifespan runs the Telegram poller."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from cashflow.auth import IpLimiter, require_user
from cashflow.web import api

STATIC = Path(__file__).resolve().parent / "static"
APP_NAME = "Cashflow"
# Sementara, sampai halaman Resume dibuat.
HOME_HTML = f"""<!DOCTYPE html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{APP_NAME}</title>
<link rel="icon" type="image/svg+xml" href="/static/icon.svg">
<link rel="stylesheet" href="/static/app.css">
</head>
<body>
<main class="page"><h1>{APP_NAME}</h1><p class="muted">Halaman Resume belum tersedia.</p></main>
</body>
</html>
"""


_BASE_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"same-origin"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
]
HSTS = (b"strict-transport-security", b"max-age=31536000")


CSP = (b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       b"connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
# Inline styles are allowed (page JS sets style attributes); scripts are not.


class SecurityHeaders:
    """Pure ASGI middleware: adds security headers to every HTTP response.
    HSTS only when COOKIE_SECURE=true, i.e. the site is served over HTTPS."""

    def __init__(self, app, hsts: bool):
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        extra = [*_BASE_HEADERS, (b"content-security-policy", CSP)]
        if self.hsts:
            extra.append(HSTS)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [h for h in extra if h[0] not in names]
            await send(message)

        await self.app(scope, receive, send_with_headers)


def _page_route(name: str):
    async def page():
        return FileResponse(STATIC / f"{name}.html")
    return page


async def _home():
    return HTMLResponse(HOME_HTML)


def create_app(session_factory, env, poller=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if poller is not None:
            await poller.start()
        try:
            yield
        finally:
            if poller is not None:
                await poller.stop()

    app = FastAPI(title=APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.session_factory = session_factory
    app.state.env = env
    app.state.poller = poller
    app.state.login_limiter = IpLimiter()  # failed /api/login and /api/password per client IP
    app.state.diag_last = {}  # waktu tes koneksi terakhir, untuk jeda antar tes

    app.add_api_route("/", _home, methods=["GET"], include_in_schema=False, dependencies=[Depends(require_user)])
    app.add_api_route("/login", _page_route("login"), methods=["GET"], include_in_schema=False)
    app.mount("/static", StaticFiles(directory=STATIC, check_dir=False), name="static")
    app.include_router(api.router)
    app.add_middleware(SecurityHeaders, hsts=env.cookie_secure)
    return app

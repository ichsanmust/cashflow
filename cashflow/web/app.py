"""FastAPI app: pages (behind login), /static and REST API; the lifespan runs the Telegram poller and the Google Sheets backup."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import sessionmaker

from cashflow.auth import IpLimiter, require_user
from cashflow.db import DB_DOWN
from cashflow.events import Hub, watch
from cashflow.web import api, categories_api, import_api, ledger_api, receipt_api, sheets_api, widget_api, ws

log = logging.getLogger(__name__)

STATIC = Path(__file__).resolve().parent / "static"
APP_NAME = "Cashflow"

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
        if scope["path"].startswith("/static/"):   # tanya server dulu, supaya update tidak tercampur file lama
            extra.append((b"cache-control", b"no-cache"))

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                names = {k.lower() for k, _ in message.get("headers", [])}
                message["headers"] = list(message.get("headers", [])) + [h for h in extra if h[0] not in names]
            await send(message)

        await self.app(scope, receive, send_with_headers)


DB_MESSAGE = "Database sedang tidak bisa dihubungi. Coba lagi sebentar."


async def _db_down(request, exc):
    log.error("database tidak bisa dihubungi: %s", type(exc).__name__)
    return JSONResponse({"detail": DB_MESSAGE}, status_code=503)


def _page_route(name: str):
    async def page():
        return FileResponse(STATIC / f"{name}.html")
    return page


def create_app(session_factory, env, poller=None, sheets=None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if poller is not None:
            await poller.start()
        if sheets is not None:
            await sheets.start()
        try:
            yield
        finally:
            if sheets is not None:
                await sheets.stop()
            if poller is not None:
                await poller.stop()

    app = FastAPI(title=APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    for error in DB_DOWN:
        app.add_exception_handler(error, _db_down)
    app.state.session_factory = session_factory
    app.state.env = env
    app.state.poller = poller
    app.state.sheets = sheets
    app.state.hub = hub = Hub()
    if isinstance(session_factory, sessionmaker):
        watch(session_factory, hub, after=None if sheets is None else lambda: sheets.changed())
    if poller is not None:
        poller.on_change = lambda: hub.publish("bot", poller.status())
    if sheets is not None:
        sheets.on_change = lambda: hub.publish("sheets")
    app.state.login_limiter = IpLimiter()  # failed /api/login and /api/password per client IP
    app.state.import_turn = asyncio.Lock()
    app.state.diag_last = {}  # waktu tes koneksi terakhir, untuk jeda antar tes

    for path, name in (("/", "summary"), ("/transactions", "transactions"), ("/settings", "settings")):
        app.add_api_route(path, _page_route(name), methods=["GET"], include_in_schema=False,
                          dependencies=[Depends(require_user)])
    app.add_api_route("/login", _page_route("login"), methods=["GET"], include_in_schema=False)
    app.mount("/static", StaticFiles(directory=STATIC, check_dir=False), name="static")
    app.include_router(api.router)
    app.include_router(ledger_api.router)
    app.include_router(categories_api.router)
    app.include_router(import_api.router)
    app.include_router(receipt_api.router)
    app.include_router(sheets_api.router)
    app.include_router(widget_api.router)
    app.include_router(ws.router)
    app.add_middleware(SecurityHeaders, hsts=env.cookie_secure)
    return app

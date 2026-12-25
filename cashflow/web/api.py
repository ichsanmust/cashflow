"""REST API: auth, health, setting, tes Telegram dan status bot. Shared objects live on app.state: session_factory, env, poller.
No secret is ever returned."""
from __future__ import annotations

import ipaddress
import logging
import time
from contextlib import contextmanager

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from cashflow import auth, diagnostics
from cashflow.ai import connections
from cashflow.ai.receipt import NotConfigured
from cashflow.auth import IpLocked, LoginFailed, LoginLocked, check_origin, require_user
from cashflow.db import run_db
from cashflow.settings_store import load_settings, public_settings, save_settings

log = logging.getLogger(__name__)

TEST_COOLDOWN_S = 5

router = APIRouter(prefix="/api")
authed = [Depends(require_user)]
mutating = [Depends(require_user), Depends(check_origin)]


def _now() -> int:
    return int(time.time())


# ---- auth --------------------------------------------------------------------
class LoginBody(BaseModel):
    username: str
    password: str


class PasswordBody(BaseModel):
    old: str
    new: str


IP_LOCKED = "terlalu banyak percobaan gagal dari alamat ini, coba lagi nanti"


def _client_ip(request: Request) -> str:
    """Limiter key. Behind Caddy this is the real client (uvicorn trusts X-Forwarded-For from 127.0.0.1
    only). IPv6 is keyed by its /64, since one host usually owns a whole /64."""
    host = request.client.host if request.client else "unknown"
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return host
    if addr.version == 6:
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


def _ip_guard(request: Request) -> tuple:
    """Cheap early refusal; the authoritative check runs again inside auth's login lock."""
    limiter, ip, now = request.app.state.login_limiter, _client_ip(request), _now()
    if limiter.blocked(ip, now):
        raise HTTPException(429, IP_LOCKED)
    return limiter, ip, now


@router.post("/login", dependencies=[Depends(check_origin)])
def post_login(body: LoginBody, request: Request):
    # Sync def on purpose: auth.login holds a threading.Lock around PBKDF2 (runs in the threadpool).
    limiter, ip, now = _ip_guard(request)
    with request.app.state.session_factory() as s:
        try:
            token = auth.login(s, body.username, body.password, now, limiter=limiter, ip=ip)
        except IpLocked:
            raise HTTPException(429, IP_LOCKED) from None
        except LoginLocked:
            raise HTTPException(429, "login terkunci sementara, coba lagi nanti") from None
        except LoginFailed:
            raise HTTPException(401, "username atau password salah") from None
    resp = JSONResponse({"ok": True})
    auth.set_session_cookie(resp, token, secure=request.app.state.env.cookie_secure)
    return resp


@router.post("/logout", dependencies=[Depends(check_origin)])
def post_logout(request: Request):
    token = request.cookies.get(auth.COOKIE_NAME)
    if token:
        with request.app.state.session_factory() as s:
            auth.logout(s, token)
    resp = JSONResponse({"ok": True})
    auth.clear_session_cookie(resp)
    return resp


@router.post("/password", dependencies=[Depends(check_origin)])
def post_password(body: PasswordBody, request: Request, user=Depends(require_user)):
    limiter, ip, now = _ip_guard(request)
    with request.app.state.session_factory() as s:
        try:
            auth.change_password(s, user, body.old, body.new, now, request.cookies.get(auth.COOKIE_NAME),
                                 limiter=limiter, ip=ip)
        except IpLocked:
            raise HTTPException(429, IP_LOCKED) from None
        except LoginFailed:
            raise HTTPException(400, "password lama salah") from None
        except ValueError as e:
            raise HTTPException(422, f"new: {e}") from None
    return {"ok": True}


# ---- health -----------------------------------------------------------------
@router.get("/health")
def get_health(request: Request):
    """Public. Never raises: 503 when the database check fails."""
    try:
        with request.app.state.session_factory() as s:
            s.execute(text("SELECT 1"))
        db = True
    except Exception:
        log.warning("health: database check failed")
        db = False
    return JSONResponse({"status": "ok" if db else "degraded", "db": db}, status_code=200 if db else 503)


# ---- setting dan bot ---------------------------------------------------------
@router.get("/settings", dependencies=authed)
def get_settings(request: Request):
    with request.app.state.session_factory() as s:
        return public_settings(load_settings(s))


@router.post("/settings", dependencies=mutating)
def post_settings(request: Request, changes: dict):
    with request.app.state.session_factory() as s:
        try:
            return public_settings(save_settings(s, changes))
        except ValueError as e:
            raise HTTPException(422, str(e)) from None


def _cooldown(request: Request, name: str) -> None:
    last = request.app.state.diag_last
    now = time.monotonic()
    if now - last.get(name, -TEST_COOLDOWN_S) < TEST_COOLDOWN_S:
        raise HTTPException(429, f"tunggu {TEST_COOLDOWN_S} detik sebelum tes lagi")
    last[name] = now


@router.post("/test/telegram", dependencies=mutating)
async def post_test_telegram(request: Request):
    _cooldown(request, "telegram")
    st = await run_db(request.app.state.session_factory, load_settings)
    return await diagnostics.check_telegram(st.telegram_bot_token, st.telegram_chat_id)


# ---- koneksi AI ----------------------------------------------------------------
@contextmanager
def _ai_errors():
    try:
        yield
    except LookupError as e:
        raise HTTPException(404, str(e)) from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    except NotConfigured as e:
        raise HTTPException(409, str(e)) from None


@router.get("/ai", dependencies=authed)
def get_ai(request: Request):
    with request.app.state.session_factory() as s:
        return connections.public(s)


@router.post("/ai", dependencies=mutating, status_code=201)
def post_ai(request: Request, data: dict):
    with request.app.state.session_factory() as s, _ai_errors():
        connections.save(s, data)
        return connections.public(s)


@router.put("/ai/{conn_id}", dependencies=mutating)
def put_ai(request: Request, conn_id: int, data: dict):
    with request.app.state.session_factory() as s, _ai_errors():
        connections.save(s, data, conn_id)
        return connections.public(s)


@router.delete("/ai/{conn_id}", dependencies=mutating)
def delete_ai(request: Request, conn_id: int):
    with request.app.state.session_factory() as s, _ai_errors():
        connections.delete(s, conn_id)
        return connections.public(s)


@router.post("/ai/{conn_id}/activate", dependencies=mutating)
def post_ai_activate(request: Request, conn_id: int):
    with request.app.state.session_factory() as s, _ai_errors():
        connections.activate(s, conn_id)
        return connections.public(s)


@router.post("/ai/{conn_id}/test", dependencies=mutating)
async def post_ai_test(request: Request, conn_id: int):
    _cooldown(request, "ai")

    def load(s):
        c = connections.get(s, conn_id)
        return connections.client_for(c), c.model
    with _ai_errors():
        client, model = await run_db(request.app.state.session_factory, load)
    return await diagnostics.check_ai(client, model, _now())


@router.get("/bot/status", dependencies=authed)
async def get_bot_status(request: Request):
    poller = request.app.state.poller
    return {"state": "off", "detail": ""} if poller is None else poller.status()

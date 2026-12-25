"""REST API: auth dan health. Shared objects live on app.state: session_factory, env, poller.
No secret is ever returned."""
from __future__ import annotations

import ipaddress
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text

from cashflow import auth
from cashflow.auth import IpLocked, LoginFailed, LoginLocked, check_origin, require_user

log = logging.getLogger(__name__)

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
async def get_health(request: Request):
    """Public. Never raises: 503 when the database check fails."""
    try:
        with request.app.state.session_factory() as s:
            s.execute(text("SELECT 1"))
        db = True
    except Exception:
        log.warning("health: database check failed")
        db = False
    return JSONResponse({"status": "ok" if db else "degraded", "db": db}, status_code=200 if db else 503)

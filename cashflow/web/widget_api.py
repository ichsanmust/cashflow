"""REST widget iPhone. /api/widget dibuka dengan token widget, bukan cookie login; token itu tidak berlaku di alamat lain."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response

from cashflow import widget
from cashflow.web.api import _now, authed, mutating

router = APIRouter(prefix="/api/widget")


@router.get("")
def get_widget(request: Request, response: Response):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    response.headers["Cache-Control"] = "no-store"
    with request.app.state.session_factory() as s:
        if scheme.lower() != "bearer" or not widget.valid(s, token.strip()):
            raise HTTPException(401, "Token widget tidak berlaku", headers={"WWW-Authenticate": "Bearer"})
        return widget.data(s, _now())


@router.get("/token", dependencies=authed)
def get_token(request: Request):
    with request.app.state.session_factory() as s:
        return widget.status(s)


@router.post("/token", dependencies=mutating, status_code=201)
def post_token(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with request.app.state.session_factory() as s:
        token = widget.create(s, _now())
        return {**widget.status(s), "token": token}


@router.delete("/token", dependencies=mutating)
def delete_token(request: Request):
    with request.app.state.session_factory() as s:
        widget.revoke(s)
        return widget.status(s)

"""WS /ws: meneruskan kabar dari Hub ke browser yang sudah login, sebagai {type, data}."""
from __future__ import annotations

import asyncio
import logging
import time

import anyio
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from cashflow.auth import COOKIE_NAME, _netloc, user_for_token

log = logging.getLogger(__name__)

CLOSE_UNAUTHORIZED = 4401
CLOSE_BAD_ORIGIN = 4403

HEARTBEAT_S = 25   # browser menganggap sambungan mati bila lebih dari semenit tanpa kabar

router = APIRouter()


def _authorized(ws: WebSocket) -> bool:
    with ws.app.state.session_factory() as s:
        return user_for_token(s, ws.cookies.get(COOKIE_NAME), int(time.time())) is not None


async def _pump(ws: WebSocket, queue: asyncio.Queue, scope: anyio.CancelScope) -> None:
    try:
        while True:
            try:
                message = await asyncio.wait_for(queue.get(), HEARTBEAT_S)
            except TimeoutError:
                if not await asyncio.to_thread(_authorized, ws):   # logout, ganti password, atau login kedaluwarsa
                    await ws.close(CLOSE_UNAUTHORIZED)
                    break
                message = {"type": "ping", "data": None}
            await ws.send_json(message)
    except Exception as e:   # browser hilang saat dikirimi
        log.debug("ws berhenti: %s", type(e).__name__)
    scope.cancel()


async def _until_disconnect(ws: WebSocket) -> None:
    while (await ws.receive())["type"] != "websocket.disconnect":
        pass


@router.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    await ws.accept()   # dulu, supaya browser menerima kode penutupnya
    if _netloc(ws.headers.get("origin")) != ws.url.netloc.lower():
        await ws.close(CLOSE_BAD_ORIGIN)
        return
    if not await asyncio.to_thread(_authorized, ws):
        await ws.close(CLOSE_UNAUTHORIZED)
        return
    hub = ws.app.state.hub
    queue = hub.subscribe()
    try:
        await ws.send_json({"type": "ready", "data": None})
        async with anyio.create_task_group() as tg:
            tg.start_soon(_pump, ws, queue, tg.cancel_scope)
            await _until_disconnect(ws)
            tg.cancel_scope.cancel()
    except WebSocketDisconnect:
        pass
    finally:
        hub.unsubscribe(queue)

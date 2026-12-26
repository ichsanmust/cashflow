import asyncio

import pytest
from starlette.websockets import WebSocketDisconnect

from cashflow import events, ledger
from cashflow.bot.poller import Poller
from cashflow.events import Hub, Progress
from cashflow.ledger import TxInput
from cashflow.models import Transaction
from cashflow.web.app import create_app
from conftest import NOW, ORIGIN
from test_import_api import CHOSEN, COMMIT, send
from test_receipt_api import URL, answer, jpeg  # noqa: F401

JOB = "ab" * 16
TX = {"type": "out", "occurred_at": "2026-12-25T10:00", "description": "Kopi", "amount": 5000, "category_id": 1}


def closed_with(client, headers):
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect("/ws", headers=headers) as ws:
            ws.receive_json()
    return e.value.code


def test_needs_login_and_origin(anon_client, client):
    anon_client.cookies.clear()
    assert closed_with(client, {"Origin": "http://evil.example"}) == 4403
    del client.headers["Origin"]
    assert closed_with(client, {}) == 4403
    client.cookies.clear()
    assert closed_with(client, ORIGIN) == 4401


def test_every_change_is_announced_without_its_content(client):
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_json()["type"] == "ready"
        changed = {"type": "transactions", "data": None}
        tx = client.post("/api/transactions", json=TX).json()
        assert ws.receive_json() == changed
        client.put(f"/api/transactions/{tx['id']}", json={**TX, "amount": 6000})
        assert ws.receive_json() == changed
        client.delete(f"/api/transactions/{tx['id']}")
        assert ws.receive_json() == changed
        send(client, COMMIT, options=CHOSEN)
        assert ws.receive_json() == changed


def test_only_committed_changes(app, session_factory):
    seen = []
    app.state.hub.publish = lambda *a: seen.append(a[0])
    tx = TxInput("out", NOW, "Kopi", 5000, 0, None)
    with session_factory() as s:
        ledger.create(s, tx, NOW)
        s.rollback()
        s.query(Transaction).count()
        s.commit()
        assert seen == []
        ledger.create(s, tx, NOW)   # jalur yang sama dipakai bot
        s.commit()
        assert seen == ["transactions"]


def test_bot_status_is_announced(session_factory, env):
    poller = Poller(session_factory)
    seen, app = [], create_app(session_factory, env, poller)
    app.state.hub.publish = lambda *a: seen.append(a)
    poller._set("connecting")
    poller._set("connecting")
    assert seen == [("bot", {"state": "connecting", "detail": ""})]


def test_progress_of_import_and_receipt(client, answer):  # noqa: F811
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        send(client, COMMIT, options=CHOSEN, **{"X-Progress-Id": JOB})
        got = [ws.receive_json() for _ in range(4)]
        assert [m["data"] and m["data"]["text"] for m in got] == ["Membaca file", "Memeriksa baris", "Menyimpan transaksi", None]
        assert got[2]["data"] == {"id": JOB, "text": "Menyimpan transaksi", "done": 2, "total": 2}
        client.post(URL, content=jpeg(), headers={"X-Progress-Id": JOB})
        assert [ws.receive_json()["data"]["text"] for _ in range(2)] == ["Menyiapkan gambar", "AI sedang membaca"]


def test_bad_job_ids_send_nothing_and_updates_are_spaced(monkeypatch):
    seen, hub = [], Hub()
    hub.publish = lambda kind, data: seen.append(data["done"])
    for job in (None, "", "x" * 20, "ab"):
        Progress(hub, job)("Membaca")
    assert seen == []
    monkeypatch.setattr(events.time, "monotonic", lambda: 5.0)
    p = Progress(hub, JOB)
    for i in (1, 2, 3, 9):
        p("Memeriksa", i, 9)
    assert seen == [1, 9]


async def test_slow_browser_is_told_to_reload():
    hub = Hub()
    queue = hub.subscribe()
    for _ in range(events.QUEUE + 1):
        hub.publish("transactions")
    await asyncio.sleep(0)
    assert queue.qsize() == 1 and queue.get_nowait() == events.RESYNC
    hub.unsubscribe(queue)
    hub.publish("transactions")
    await asyncio.sleep(0)
    assert queue.empty()


def test_heartbeat_and_logout(client, monkeypatch):
    monkeypatch.setattr("cashflow.web.ws.HEARTBEAT_S", 0.05)
    with client.websocket_connect("/ws") as ws:
        assert [ws.receive_json()["type"] for _ in range(2)] == ["ready", "ping"]
        client.post("/api/logout", json={})
        with pytest.raises(WebSocketDisconnect) as e:
            for _ in range(50):
                ws.receive_json()
        assert e.value.code == 4401

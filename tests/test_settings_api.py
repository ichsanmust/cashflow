import asyncio
import logging
from urllib.parse import parse_qs

import httpx
import pytest

from cashflow import diagnostics
from cashflow.web.app import create_app
from conftest import ORIGIN, PW, _client

TOKEN = "123456789:" + "A" * 35
CHAT = "987654321"


@pytest.mark.parametrize("method,path", [("get", "/api/settings"), ("post", "/api/settings"),
                                         ("post", "/api/test/telegram"), ("get", "/api/bot/status")])
def test_requires_login(anon_client, method, path):
    assert getattr(anon_client, method)(path, headers=ORIGIN).status_code == 401


@pytest.mark.parametrize("path", ["/api/settings", "/api/test/telegram"])
def test_post_checks_origin(client, path):
    assert client.post(path, json={}, headers={"Origin": "http://jahat.example"}).status_code == 403


def test_save_and_read_settings(client):
    r = client.post("/api/settings", json={"telegram_bot_token": TOKEN, "telegram_chat_id": CHAT, "owner_names": "Budi"})
    assert r.status_code == 200
    got = client.get("/api/settings")
    assert got.json() == r.json() and got.json()["owner_names"] == "Budi"
    assert TOKEN not in got.text and CHAT not in got.text


def test_invalid_setting_is_422_and_hides_value(client):
    r = client.post("/api/settings", json={"telegram_chat_id": "-100123"})
    assert r.status_code == 422 and "telegram_chat_id" in r.json()["detail"] and "-100123" not in r.text


def test_telegram_test_uses_stored_settings(client, monkeypatch):
    seen = []

    async def fake(token, chat_id):
        seen.append((token, chat_id))
        return {"ok": True, "detail": "terkirim"}

    monkeypatch.setattr(diagnostics, "check_telegram", fake)
    client.post("/api/settings", json={"telegram_bot_token": TOKEN, "telegram_chat_id": CHAT})
    assert client.post("/api/test/telegram").json() == {"ok": True, "detail": "terkirim"}
    assert seen == [(TOKEN, CHAT)]
    assert client.post("/api/test/telegram").status_code == 429  # jeda antar tes


def test_bot_status_without_poller(client):
    assert client.get("/api/bot/status").json() == {"state": "off", "detail": ""}


def test_bot_status_from_poller(app, session_factory, env):
    class Poller:
        def status(self):
            return {"state": "running", "detail": "ok"}

    c = _client(create_app(session_factory, env, Poller()))  # `app` sudah membuat usernya
    assert c.post("/api/login", json={"username": "owner", "password": PW}, headers=ORIGIN).status_code == 200
    assert c.get("/api/bot/status").json() == {"state": "running", "detail": "ok"}


# ---- check_telegram ------------------------------------------------------------------------
def _check(handler, token=TOKEN, chat_id=CHAT):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await diagnostics.check_telegram(token, chat_id, http)
    return asyncio.run(run())


def test_check_telegram_sends_message_without_logging_token(caplog):
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"ok": True})

    caplog.set_level(logging.INFO)
    assert _check(handler)["ok"] is True
    assert str(seen[0].url) == f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    assert parse_qs(seen[0].content.decode()) == {
        "chat_id": [CHAT], "text": ["Notifikasi dari Cashflow akan masuk ke chat ini."]}
    assert TOKEN not in caplog.text


def test_check_telegram_error_is_scrubbed():
    def handler(req):
        return httpx.Response(400, json={"ok": False, "description": f"bad {TOKEN} chat {CHAT}"})

    out = _check(handler)
    assert out == {"ok": False, "detail": "Telegram HTTP 400: bad *** chat ***"}


def test_check_telegram_network_error_names_type_only():
    def handler(req):
        raise httpx.ConnectError(f"gagal ke {req.url}")

    out = _check(handler)
    assert out == {"ok": False, "detail": "Gagal menghubungi Telegram: ConnectError"}


@pytest.mark.parametrize("token,chat_id", [("", CHAT), (TOKEN, "")])
def test_check_telegram_needs_both(token, chat_id):
    def handler(req):
        raise AssertionError("tidak boleh ada request")

    assert _check(handler, token, chat_id)["ok"] is False

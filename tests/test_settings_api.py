import asyncio
import logging
from urllib.parse import parse_qs

import httpx
import pytest

from cashflow import diagnostics
from cashflow.ai.llm import LLMError, LLMResult
from cashflow.settings_store import AppSettings
from cashflow.web.app import create_app
from conftest import NOW, ORIGIN, PW, _client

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


# ---- tes baca gambar ------------------------------------------------------------------------
AI = {"ai_kind": "openai", "ai_base_url": "https://ai.example.com/v1", "ai_model": "m", "ai_api_key": "sk-rahasia-123"}


class FakeAI:
    def __init__(self, answer):
        self.answer = answer

    async def chat(self, model, system, user, images=()):
        assert len(images) == 1 and images[0][:3] == b"\xff\xd8\xff"
        if isinstance(self.answer, Exception):
            raise self.answer
        return LLMResult(self.answer, 1, 1, 1)


def _check_ai(answer, **changes):
    return asyncio.run(diagnostics.check_ai(AppSettings(**{**AI, **changes}), NOW, client=FakeAI(answer)))


def test_check_ai_reads_the_sample():
    assert _check_ai('{"tipe":"keluar","nilai":12345}')["ok"] is True


@pytest.mark.parametrize("answer", ['{"tipe":"keluar","nilai":999}', '{"nilai":null}'])
def test_check_ai_wrong_number_means_it_cannot_see(answer):
    r = _check_ai(answer)
    assert r["ok"] is False and "membaca gambar" in r["detail"]


def test_check_ai_shows_provider_message():
    r = _check_ai(LLMError("LLM HTTP 400", "model has no vision"))
    assert r["ok"] is False and "LLM HTTP 400" in r["detail"] and "no vision" in r["detail"]


def test_check_ai_not_configured():
    assert _check_ai("", ai_model="") == {"ok": False, "detail": "Koneksi AI belum lengkap di Setting."}


def test_ai_test_endpoint_uses_stored_settings(client, monkeypatch):
    seen = {}

    async def fake(st, now):
        seen["key"] = st.ai_api_key
        return {"ok": True, "detail": "x"}
    monkeypatch.setattr(diagnostics, "check_ai", fake)
    assert client.post("/api/settings", json=AI).status_code == 200
    assert client.post("/api/test/ai").json() == {"ok": True, "detail": "x"}
    assert seen["key"] == AI["ai_api_key"]
    assert client.post("/api/test/ai").status_code == 429

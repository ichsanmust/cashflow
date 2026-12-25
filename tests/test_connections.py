import json

import pytest

from cashflow import diagnostics
from cashflow.ai import connections, receipt
from cashflow.ai.llm import AnthropicClient, LLMClient
from cashflow.ai.receipt import NotConfigured
from cashflow.models import AIConnection
from conftest import NOW

KEY = "sk-rahasia-123"
GEMMA = {"name": "NanoGPT - Gemma", "kind": "openai", "base_url": "https://nano.example.com/v1", "model": "google/gemma",
         "thinking": "auto", "api_key": KEY}
CLAUDE = {"name": "Claude", "kind": "anthropic", "base_url": "https://api.example.com/v1/messages", "model": "claude-x",
          "thinking": "off", "api_key": "sk-ant-456789"}


def test_first_connection_is_used_and_key_is_hidden(session):
    a, b = connections.save(session, GEMMA), connections.save(session, CLAUDE)
    out = connections.public(session)
    assert [(c["name"], c["active"], c["key_ok"]) for c in out] == [("NanoGPT - Gemma", True, True), ("Claude", False, True)]
    assert KEY not in json.dumps(out) and KEY not in a.api_key_enc and "api_key_enc" not in out[0]
    x, y = connections.client_for(a), connections.client_for(b)
    assert type(x) is LLMClient and x.base_url == "https://nano.example.com/v1/chat/completions" and x.thinking == "auto"
    assert type(y) is AnthropicClient and y.base_url == "https://api.example.com" and y.thinking == "off"


async def test_reading_follows_the_connection_in_use(session, session_factory, monkeypatch):
    seen = []

    async def read(client, model, images, now, on_usage):
        seen.append((client.base_url, client._api_key, model))
    monkeypatch.setattr(receipt, "read", read)
    with pytest.raises(NotConfigured, match="belum diisi"):
        await connections.read_active(session_factory, [b"x"], NOW)
    connections.save(session, GEMMA)
    b = connections.save(session, CLAUDE)
    await connections.read_active(session_factory, [b"x"], NOW)
    connections.activate(session, b.id)
    await connections.read_active(session_factory, [b"x"], NOW)
    assert seen == [("https://nano.example.com/v1/chat/completions", KEY, "google/gemma"),
                    ("https://api.example.com", "sk-ant-456789", "claude-x")]


@pytest.mark.parametrize("change", [
    {"name": ""}, {"name": "n" * 61}, {"name": "a\nb"}, {"kind": "gemini"}, {"kind": []}, {"thinking": True}, {"thinking": {}},
    {"model": ""}, {"model": "m" * 101}, {"base_url": "http://a.example.com"}, {"base_url": "https://localhost/v1"},
    {"base_url": "https://u:p@a.example.com"}, {"base_url": "https://a.example.com/v1?key=x"}, {"base_url": None},
    {"api_key": ""}, {"api_key": "pendek"}, {"api_key": "ada spasi di sini"}])
def test_invalid_values_rejected(session, change):
    key, value = next(iter(change.items()))
    with pytest.raises(ValueError, match=f"^{key}: ") as e:
        connections.save(session, {**GEMMA, **change})
    assert key != "api_key" or not value or value not in str(e.value)
    assert session.query(AIConnection).count() == 0


def test_edit_keeps_the_key_only_for_the_same_server(session):
    c = connections.save(session, GEMMA)
    edit = {**GEMMA, "api_key": "", "model": "baru", "base_url": "https://nano.example.com/v2"}
    connections.save(session, edit, c.id)
    assert c.model == "baru" and connections.client_for(c)._api_key == KEY
    with pytest.raises(ValueError, match="^api_key: "):
        connections.save(session, {**edit, "base_url": "https://lain.example.com/v1"}, c.id)
    session.rollback()
    assert "nano.example.com" in session.get(AIConnection, c.id).base_url


def test_names_are_unique(session):
    connections.save(session, GEMMA)
    with pytest.raises(ValueError, match="^name: "):
        connections.save(session, {**CLAUDE, "name": "nanogpt - gemma"})


def test_connection_in_use_cannot_be_deleted(session):
    a, b = connections.save(session, GEMMA), connections.save(session, CLAUDE)
    with pytest.raises(ValueError, match="sedang dipakai"):
        connections.delete(session, a.id)
    connections.delete(session, b.id)
    assert [c["name"] for c in connections.public(session)] == ["NanoGPT - Gemma"]


async def test_unreadable_key_is_explained(session, session_factory, secret_key_file):
    a = connections.save(session, GEMMA)
    secret_key_file.unlink()
    assert connections.public(session)[0]["key_ok"] is False
    with pytest.raises(NotConfigured, match="Isi ulang"):
        await connections.read_active(session_factory, [b"x"], NOW)
    connections.save(session, GEMMA, a.id)
    assert connections.public(session)[0]["key_ok"] is True


# ---- API --------------------------------------------------------------------------------------
def test_api_manages_connections(client, monkeypatch):
    r = client.post("/api/ai", json=GEMMA)
    assert r.status_code == 201 and KEY not in r.text
    second = client.post("/api/ai", json=CLAUDE).json()[1]["id"]
    assert client.post(f"/api/ai/{second}/activate").json()[1]["active"] is True
    assert client.delete(f"/api/ai/{second}").status_code == 422
    assert client.put(f"/api/ai/{second}", json={**CLAUDE, "api_key": "", "model": "z"}).json()[1]["model"] == "z"
    assert client.put(f"/api/ai/{second}", json={**CLAUDE, "model": ""}).json()["detail"].startswith("model: ")
    seen = []

    async def fake(cl, model, now):
        seen.append((cl._api_key, model))
        return {"ok": True, "detail": "x"}
    monkeypatch.setattr(diagnostics, "check_ai", fake)
    assert client.post(f"/api/ai/{second}/test").json() == {"ok": True, "detail": "x"}
    assert seen == [(CLAUDE["api_key"], "z")]
    assert client.post(f"/api/ai/{second}/test").status_code == 429   # jeda antar tes
    first = client.get("/api/ai").json()[0]["id"]
    assert len(client.delete(f"/api/ai/{first}").json()) == 1
    assert client.post("/api/ai/999/activate").status_code == 404


def test_api_needs_login_and_origin(client, anon_client):
    calls = [("post", "/api/ai"), ("put", "/api/ai/1"), ("delete", "/api/ai/1"), ("post", "/api/ai/1/activate"),
             ("post", "/api/ai/1/test")]
    for method, path in calls:
        body = {"json": GEMMA} if path in ("/api/ai", "/api/ai/1") and method != "delete" else {}
        assert anon_client.request(method, path, headers={"Origin": "http://testserver"}, **body).status_code == 401
        assert client.request(method, path, headers={"Origin": "http://evil.example"}, **body).status_code == 403
    assert anon_client.get("/api/ai").status_code == 401

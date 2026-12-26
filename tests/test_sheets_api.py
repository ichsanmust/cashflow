import asyncio
import json

import pytest

from cashflow import ledger
from cashflow.ledger import TxInput
from cashflow.sheets import config
from cashflow.sheets.layout import fingerprint
from cashflow.sheets.sync import SheetSync
from conftest import NOW
from test_sheets_sync import KEY_PEM, key_json, link

SECRET = KEY_PEM.splitlines()[1]   # potongan isi kunci, tanpa baris pembuka
EMAIL = "x@proyek.iam.gserviceaccount.com"


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch):
    monkeypatch.setattr("cashflow.web.sheets_api._now", lambda: NOW)


@pytest.fixture
def sheets(app, session_factory):
    """SheetSync asli yang tidak dijalankan; panggilan changed dan request dicatat."""
    obj = SheetSync(session_factory)
    obj.calls = []

    def request(approve, years=None):
        asyncio.get_running_loop()   # hanya sah dari event loop
        obj.calls.append(("request", approve, years))
    obj.changed = lambda: obj.calls.append(("changed",))
    obj.request = request
    app.state.sheets = obj
    return obj


def save(session_factory, **changes):
    with session_factory() as s:
        config.save(s, changes)


def configure(session_factory):
    save(session_factory, key=key_json(), links={"2026": link("a" * 44)})


@pytest.mark.parametrize("method, url", [("get", "/api/sheets"), ("put", "/api/sheets"), ("post", "/api/sheets/sync")])
def test_needs_login(anon_client, method, url):
    r = anon_client.request(method, url, headers={"Origin": "http://testserver"})
    assert r.status_code == 401


@pytest.mark.parametrize("method, url", [("put", "/api/sheets"), ("post", "/api/sheets/sync")])
def test_changes_need_a_valid_origin(client, sheets, session_factory, method, url):
    configure(session_factory)
    r = client.request(method, url, json={"auto": False}, headers={"Origin": "http://jahat.example"})
    assert r.status_code == 403 and sheets.calls == []


def test_empty_setup_shows_the_current_year(client):
    assert client.get("/api/sheets").json() == {
        "email": "", "key_set": False, "key_unreadable": False, "auto": True, "running": False,
        "years": [{"year": 2026, "link": "", "count": 0, "state": "no_link", "message": "", "missing": 0, "last": None}]}


def test_the_five_states(client, session_factory):
    save(session_factory, links={str(y): link(c * 44) for y, c in ((2025, "a"), (2024, "b"), (2023, "c"), (2022, "d"))})
    with session_factory() as s:
        ledger.create(s, TxInput("out", NOW, "Kopi", 5000), NOW)   # 2026 tanpa link
        s.commit()
        config.save_state(s, 2025, config.YearState(problem="Rem.", missing=12))
        config.save_state(s, 2024, config.YearState(problem="Bagikan dulu."))
        config.save_state(s, 2022, config.YearState(ok_ts=NOW, how="manual", count=3, synced=fingerprint([]), sheet_id="d" * 44))
    years = client.get("/api/sheets").json()["years"]
    assert [(y["year"], y["state"]) for y in years] == [
        (2026, "no_link"), (2025, "blocked"), (2024, "error"), (2023, "pending"), (2022, "ok")]
    assert years[1]["missing"] == 12 and years[2]["message"] == "Bagikan dulu."
    assert years[4]["last"] == {"at": "2026-12-25T13:00", "how": "manual", "count": 3}
    assert years[4]["link"] == link("d" * 44) and years[0]["count"] == 1


def test_put_saves_and_never_returns_the_key(client, sheets):
    r = client.put("/api/sheets", json={"key": key_json(), "auto": False, "links": {"2026": link("a" * 44)}})
    assert r.status_code == 200 and sheets.calls == [("changed",)]
    body = r.json()
    assert (body["email"], body["key_set"], body["auto"]) == (EMAIL, True, False)
    assert body == client.get("/api/sheets").json() and body["years"][0]["link"] == link("a" * 44)
    assert SECRET not in r.text and "PRIVATE KEY" not in r.text


def test_unreadable_key(client, sheets, session_factory, secret_key_file):
    configure(session_factory)
    secret_key_file.unlink()
    r = client.get("/api/sheets").json()
    assert (r["key_set"], r["key_unreadable"], r["email"]) == (False, True, "")
    r = client.post("/api/sheets/sync")
    assert r.status_code == 409 and "kunci" in r.json()["detail"] and sheets.calls == []


def test_running_is_reported(client, sheets):
    sheets._busy = True
    assert client.get("/api/sheets").json()["running"] is True


@pytest.mark.parametrize("content", [
    json.dumps(key_json()),                       # teks, bukan objek
    json.dumps([key_json()]),
    key_json()[:-1],                              # JSON terpotong
    json.dumps({"key": {"isi": key_json()}}),
    json.dumps({"key": key_json(), "auto": "ya"}),
    json.dumps({"key": key_json(), "lain": 1}),
    json.dumps({"links": key_json()}),
    "[" * 100_000,
])
def test_put_rejects_without_echoing(client, sheets, content):
    r = client.put("/api/sheets", content=content, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)
    assert SECRET not in r.text and "PRIVATE KEY" not in r.text
    assert sheets.calls == [] and client.get("/api/sheets").json()["key_set"] is False


def test_put_names_the_bad_field(client):
    r = client.put("/api/sheets", json={"links": {"2026": "http://contoh"}})
    assert r.status_code == 422 and r.json()["detail"].startswith("links.2026: ")


@pytest.mark.parametrize("body, approve", [(None, {}), ({}, {}), ({"approve": {"2026": 12}}, {2026: 12})])
def test_sync_passes_the_approval(client, sheets, session_factory, body, approve):
    configure(session_factory)
    r = client.post("/api/sheets/sync", json=body) if body is not None else client.post("/api/sheets/sync")
    assert (r.status_code, r.json()) == (202, {"ok": True}) and sheets.calls == [("request", approve, None)]


@pytest.mark.parametrize("body", [
    {"approve": {"2026": "12"}}, {"approve": {"2026": True}}, {"approve": {"2026": 0}}, {"approve": {"2026": 1.5}},
    {"years": []}, {"years": ["rahasia"]}, {"years": [2026]}, {"years": "2026"}, {"approve": {"26": 1}}, {"approve": {"rahasia": 1}}, {"approve": [12]}, {"lain": "rahasia"}, "rahasia",
])
def test_sync_rejects_a_bad_approval(client, sheets, session_factory, body):
    configure(session_factory)
    r = client.post("/api/sheets/sync", json=body)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str) and "rahasia" not in r.text
    assert sheets.calls == []


@pytest.mark.parametrize("key, links, words, absent", [
    (False, False, ("file kunci", "link"), ()),
    (False, True, ("file kunci",), ("link",)),
    (True, False, ("link",), ("kunci",)),
])
def test_sync_says_what_is_missing(client, sheets, session_factory, key, links, words, absent):
    save(session_factory, **({"key": key_json()} if key else {}), **({"links": {"2026": link("a" * 44)}} if links else {}))
    r = client.post("/api/sheets/sync")
    detail = r.json()["detail"].lower()
    assert r.status_code == 409 and sheets.calls == []
    assert all(w in detail for w in words) and not any(w in detail for w in absent)


def test_without_a_background_process(client, session_factory):
    configure(session_factory)
    assert client.get("/api/sheets").json()["running"] is False
    assert client.put("/api/sheets", json={"auto": False}).status_code == 200
    r = client.post("/api/sheets/sync")
    assert r.status_code == 409 and "tidak aktif" in r.json()["detail"]


def test_sync_one_year(client, sheets, session_factory):
    configure(session_factory)
    assert client.post("/api/sheets/sync", json={"years": ["2026"]}).status_code == 202
    assert sheets.calls == [("request", {}, {2026})]


def test_sync_one_year_without_a_link(client, sheets, session_factory):
    configure(session_factory)
    r = client.post("/api/sheets/sync", json={"years": ["2026", "2025"]})
    assert r.status_code == 409 and "2025" in r.json()["detail"] and "2026" not in r.json()["detail"] and sheets.calls == []

import asyncio
import json

import httpx
import pytest

from cashflow import categories
from cashflow.models import Transaction
from cashflow.web import import_api
from conftest import ORIGIN
from test_importer import COLS, CSV, HEAD, xlsx

PREVIEW, COMMIT = "/api/import/preview", "/api/import/commit"
CHOSEN = {"columns": COLS, "date_order": "dmy"}


def send(client, path, data=CSV, options=None, **headers):
    h = {"X-Import-Options": options if isinstance(options, str) else json.dumps(options or {})}
    return client.post(path, content=data, headers={**h, **headers})


def count(session_factory):
    with session_factory() as s:
        return s.query(Transaction).count()


@pytest.mark.parametrize("path", [PREVIEW, COMMIT])
def test_access(anon_client, client, path):
    anon_client.cookies.clear()
    assert send(anon_client, path, options=CHOSEN, **ORIGIN).status_code == 401
    assert send(client, path, options=CHOSEN, Origin="http://jahat.example").status_code in (401, 403)


def test_preview_writes_nothing(client, session_factory):
    r = send(client, PREVIEW)   # kolom dan urutan tanggal ditebak
    assert r.status_code == 200
    body = r.json()
    assert body["headers"] == ["Timestamp", "Tipe", "Keterangan", "Nilai"] and body["date_order"] == "dmy"
    assert {k: v for k, v in body["columns"].items() if v is not None} == COLS and body["sheets"] == []
    assert (body["ready"], body["existing"], body["bad_count"], body["problem"]) == (2, 0, 1, None) and body["warnings"] == []
    assert body["bad"] == [{"row": 4, "reason": "Waktu kosong"}] and body["totals"] == {"in": 0, "out": 50_000, "net": -50_000}
    assert body["sample"][0] == {"type": "out", "occurred_at": "2026-12-25T09:05", "description": "Kopi", "category": None, "amount": 25_000,
                                 "deduction": 0, "deduction_note": None, "total": 25_000}
    assert count(session_factory) == 0


def test_preview_asks_for_missing_column(client):
    body = send(client, PREVIEW, "a,b\n1,2\n").json()
    assert body["ready"] == 0 and body["headers"] == ["a", "b"] and "Nilai" in body["problem"]


def test_commit_then_again(client, session_factory):
    assert send(client, COMMIT, options=CHOSEN).json() == {"added": 2, "existing": 0, "bad_count": 1}
    assert send(client, COMMIT, options=CHOSEN).json() == {"added": 0, "existing": 2, "bad_count": 1}
    assert count(session_factory) == 2


def test_excel_with_a_chosen_sheet(client, session_factory):
    data = xlsx(HEAD, ["01/01/2025 4:23:05", 65000, "Pengeluaran", "Netflix"], after=[("2024", [HEAD, ["01/01/2024", 7, "Masuk", "x"]])])
    first = send(client, PREVIEW, data).json()
    assert (first["sheets"], first["sheet"], first["ready"]) == (["Form_Responses1", "2024"], 0, 1)
    other = send(client, PREVIEW, data, {"sheet": 1}).json()
    assert other["sheet"] == 1 and other["sample"][0]["amount"] == 7
    done = send(client, COMMIT, data, {"sheet": 1, "columns": other["columns"], "date_order": "dmy"})
    assert done.json()["added"] == 1 and count(session_factory) == 1


@pytest.mark.parametrize("change", [{"columns": {}}, {"columns": None}, {"date_order": "x"}, {"date_order": None},
                                    {"columns": {"time": "0"}}, {"sheet": "a"}])
def test_commit_422_with_readable_detail(client, change):
    r = send(client, COMMIT, options={**CHOSEN, **change})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


@pytest.mark.parametrize("raw", ["bukan json", "[]", "{" * 5000])
def test_malformed_options(client, raw):
    r = send(client, PREVIEW, options=raw)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


@pytest.mark.parametrize("data", [b"", b"\xff\xfe", b"PK\x03\x04"])
def test_unreadable_file(client, data):
    for path in (PREVIEW, COMMIT):
        r = send(client, path, data, CHOSEN)
        assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_too_large_413(client):
    for path in (PREVIEW, COMMIT):
        assert send(client, path, b"x" * (4 * 1024 * 1024 + 1), CHOSEN).status_code == 413


async def test_next_file_is_received_only_on_its_turn(app, client):
    """File kedua belum dibaca dari jaringan selama yang pertama masih diproses."""
    first_go, received = asyncio.Event(), []

    def body(name, wait=None):
        async def chunks():
            received.append(name)
            if wait:
                await wait.wait()
            yield CSV if isinstance(CSV, bytes) else CSV.encode()
        return chunks()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://testserver", headers=ORIGIN,
                                 cookies=dict(client.cookies)) as c:
        first = asyncio.create_task(c.post("/api/import/preview", content=body("satu", first_go)))
        await asyncio.sleep(0.2)
        turn = app.state.import_turn
        assert turn.locked()
        second = asyncio.create_task(c.post("/api/import/preview", content=body("dua")))
        await asyncio.sleep(0.2)
        assert received == ["satu"]
        first_go.set()
        assert [(await r).status_code for r in (first, second)] == [200, 200]
    assert received == ["satu", "dua"] and not turn.locked()


async def test_stalled_upload_gives_up_its_turn(app, client, monkeypatch):
    monkeypatch.setattr(import_api, "READ_S", 0.1)

    async def stuck():
        yield b"a"
        await asyncio.sleep(30)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://testserver", headers=ORIGIN,
                                 cookies=dict(client.cookies)) as c:
        assert (await c.post("/api/import/preview", content=stuck())).status_code == 408
    assert not app.state.import_turn.locked()


def test_template(client, anon_client, session_factory):
    with session_factory() as s:
        categories.change(s, 1, active=False)
        s.commit()
    r = client.get("/api/import/template")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"] == 'attachment; filename="template-impor-cashflow.xlsx"'
    body = send(client, PREVIEW, r.content).json()
    assert (body["ready"], body["bad_count"], body["sample"][0]["category"]) == (1, 0, "Playing")   # yang masih aktif
    anon_client.cookies.clear()
    assert anon_client.get("/api/import/template").status_code == 401

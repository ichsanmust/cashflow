import pytest

from cashflow.models import Transaction
from conftest import ORIGIN
from test_importer import COLS, CSV

PREVIEW, COMMIT = "/api/import/preview", "/api/import/commit"
BODY = {"csv": CSV, "columns": COLS, "date_order": "dmy"}


def count(session_factory):
    with session_factory() as s:
        return s.query(Transaction).count()


@pytest.mark.parametrize("path", [PREVIEW, COMMIT])
def test_access(anon_client, client, path):
    anon_client.cookies.clear()
    assert anon_client.post(path, json=BODY, headers=ORIGIN).status_code == 401
    assert client.post(path, json=BODY, headers={"Origin": "http://jahat.example"}).status_code in (401, 403)


def test_preview_writes_nothing(client, session_factory):
    r = client.post(PREVIEW, json={"csv": CSV})   # kolom dan urutan tanggal ditebak
    assert r.status_code == 200
    body = r.json()
    assert body["headers"] == ["Timestamp", "Tipe", "Keterangan", "Nilai"] and body["date_order"] == "dmy"
    assert {k: v for k, v in body["columns"].items() if v is not None} == COLS
    assert (body["ready"], body["existing"], body["bad_count"], body["problem"]) == (2, 0, 1, None) and body["warnings"] == []
    assert body["bad"] == [{"row": 4, "reason": "Waktu kosong"}] and body["totals"] == {"in": 0, "out": 50_000, "net": -50_000}
    assert body["sample"][0] == {"type": "out", "occurred_at": "2026-12-25T09:05", "description": "Kopi", "amount": 25_000,
                                 "deduction": 0, "deduction_note": None, "total": 25_000}
    assert count(session_factory) == 0


def test_preview_asks_for_missing_column(client):
    body = client.post(PREVIEW, json={"csv": "a,b\n1,2\n"}).json()
    assert body["ready"] == 0 and body["headers"] == ["a", "b"] and "Nilai" in body["problem"]


def test_commit_then_again(client, session_factory):
    assert client.post(COMMIT, json=BODY).json() == {"added": 2, "existing": 0, "bad_count": 1}
    assert client.post(COMMIT, json=BODY).json() == {"added": 0, "existing": 2, "bad_count": 1}
    assert count(session_factory) == 2


@pytest.mark.parametrize("change", [{"columns": {}}, {"columns": None}, {"date_order": "x"}, {"date_order": None}, {"csv": ""},
                                    {"csv": 5}, {"columns": {"time": "0"}}])
def test_commit_422_with_readable_detail(client, change):
    r = client.post(COMMIT, json={**BODY, **change})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


@pytest.mark.parametrize("raw", [b"bukan json", b"[]", b"\xff", b"{" * 100_000, b'{"csv": "a,b\\ud800"}'])
def test_malformed_body(client, raw):
    r = client.post(PREVIEW, content=raw)
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_too_large_413(client):
    for path in (PREVIEW, COMMIT):
        assert client.post(path, json={**BODY, "csv": "x" * (4 * 1024 * 1024 + 1)}).status_code == 413

"""Peringatan "mungkin sudah tercatat" di form web."""
from datetime import datetime

import pytest

from cashflow import ledger
from cashflow.ledger import TxInput
from cashflow.timeutil import wib_ts
from conftest import NOW, ORIGIN

URL = "/api/similar"
ASK = {"type": "out", "occurred_at": "2026-12-20T09:00", "amount": 25_000}


@pytest.fixture
def filled(client, session_factory):
    with session_factory() as s:
        ledger.create(s, TxInput("out", wib_ts(datetime(2026, 12, 20, 23, 59)), "Kopi", 25_000), NOW, source_hash="a" * 64)
        s.commit()
    return client


@pytest.mark.parametrize("change, found", [
    ({}, True), ({"occurred_at": "2026-12-20T00:00"}, True),
    ({"occurred_at": "2026-12-21T00:00"}, False), ({"occurred_at": "2026-12-19T23:59"}, False),   # hari menurut WIB
    ({"amount": 25_001}, False), ({"type": "in"}, False),
    ({"amount": 1, "occurred_at": "2026-01-01T00:00", "source_hash": "a" * 64}, True),   # gambar yang sama
    ({"amount": 1, "source_hash": "b" * 64}, False)])
def test_similar(filled, change, found):
    r = filled.post(URL, json=ASK | change)
    assert r.status_code == 200
    match = r.json()["match"]
    assert (match and match["description"]) == ("Kopi" if found else None)


@pytest.mark.parametrize("change", [
    {"type": None}, {"type": "x"}, {"amount": 0}, {"amount": 10 ** 30}, {"amount": "25000"}, {"occurred_at": "2026-02-30T10:00"},
    {"occurred_at": "1900-01-01T00:00"}, {"occurred_at": "2026-12-20T09:00\n"}, {"source_hash": "a"}])
def test_bad_question(filled, change):
    assert filled.post(URL, json=ASK | change).status_code == 422


def test_asking_changes_nothing(filled):
    before = filled.get("/api/transactions?month=2026-12").json()
    filled.post(URL, json=ASK)
    assert filled.get("/api/transactions?month=2026-12").json() == before


def test_needs_login(anon_client):
    assert anon_client.post(URL, json=ASK, headers=ORIGIN).status_code == 401


@pytest.mark.parametrize("body", [
    r'{"type": "\ud800", "occurred_at": "2026-12-20T09:00", "amount": 1}',
    '{"type": "out", "occurred_at": "2026-12-20T09:00", "amount": NaN}', "[]", "{"])
def test_broken_body(filled, body):
    r = filled.post(URL, content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)

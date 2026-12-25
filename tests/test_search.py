"""Pencarian transaksi di semua bulan: keterangan, keterangan potongan, dan nominal."""
from datetime import datetime

import pytest

from cashflow import ledger
from cashflow.ledger import TxInput
from cashflow.timeutil import wib_ts
from conftest import NOW, ORIGIN

URL = "/api/search"
ROWS = [TxInput("out", wib_ts(datetime(2023, 2, 1, 8)), "Kopi Susu Tetangga", 25_000),
        TxInput("out", wib_ts(datetime(2025, 7, 9, 8)), "Transfer sewa", 1_000_000, 2_500, "biaya admin"),
        TxInput("in", wib_ts(datetime(2026, 1, 1, 8)), "Gaji", 10_000_000, 250_000, "BPJS"),
        TxInput("out", wib_ts(datetime(2026, 12, 1, 8)), "kopi 100% arabika_murni", 80_000)]


@pytest.fixture
def filled(client, session_factory):
    with session_factory() as s:
        for tx in ROWS:
            ledger.create(s, tx, NOW)
        s.commit()
    return client


def found(client, q):
    r = client.post(URL, json={"q": q})
    assert r.status_code == 200
    return [i["description"].split()[0] for i in r.json()["items"]]


@pytest.mark.parametrize("q, want", [
    ("kopi", ["kopi", "Kopi"]),             # semua tahun, terbaru dulu, huruf besar kecil sama saja
    ("  tetangga   KOPI ", ["Kopi"]),       # semua kata harus ada, urutannya bebas
    ("admin", ["Transfer"]), ("bpjs", ["Gaji"]),
    ("25000", ["Kopi"]), ("25.000", ["Kopi"]), ("25rb", ["Kopi"]),
    ("1002500", ["Transfer"]), ("9.750.000", ["Gaji"]), ("250000", ["Gaji"]),   # total dan potongan
    ("0", ["kopi"]), ("2500", ["Transfer"]),
    ("100%", ["kopi"]), ("%", ["kopi"]), ("_", ["kopi"]), ("\\", []), ("' or 1=1", []),
    ("9" * 30, []), ("-25000", ["Kopi"]),
    ("Rp 25.000", ["Kopi"]), ("−Rp 25.000", ["Kopi"]), ("25 rb", ["Kopi"]), ("kopi rp. 25 ribu", ["Kopi"]), ("1 jt sewa", ["Transfer"]),
    ("rp", []), ("25 rbu", []), ("tidak ada", [])])
def test_search(filled, q, want):
    assert found(filled, q) == want


def test_amount_with_a_space_also_matches_the_text_itself(filled, session_factory):
    with session_factory() as s:
        ledger.create(s, TxInput("out", NOW, "Pulsa 50 rb", 51_500), NOW)
        s.commit()
    assert found(filled, "50 rb") == ["Pulsa"]


def test_totals_and_order(filled):
    body = filled.post(URL, json={"q": "kopi"}).json()
    assert len(body["items"]) == 2
    assert body["totals"] == {"in": 0, "out": 105_000, "net": -105_000}
    assert body["items"][0]["occurred_at"] == "2026-12-01T08:00" and body["items"][0]["ai"] is None


@pytest.mark.parametrize("q", ["", "   ", "a" * 101, " ".join("abcdefghijk")])
def test_bad_query(filled, q):
    assert filled.post(URL, json={"q": q}).status_code == 422


def test_broken_emoji_is_refused(filled):
    r = filled.post(URL, content=r'{"q": "\ud800"}', headers={"Content-Type": "application/json"})
    assert r.status_code == 422


def test_needs_login(anon_client):
    assert anon_client.post(URL, json={"q": "kopi"}, headers=ORIGIN).status_code == 401

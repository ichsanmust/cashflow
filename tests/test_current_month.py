from datetime import datetime

import pytest

from cashflow import ledger
from cashflow.ledger import TxInput
from cashflow.timeutil import wib_ts


def add(s, tx_type, amount, *when):
    ledger.create(s, TxInput(tx_type, wib_ts(datetime(*when)), "x", amount), 1)


def test_compares_with_last_month_up_to_the_same_day(session):
    add(session, "in", 1000, 2026, 12, 1, 0, 0)
    add(session, "out", 300, 2026, 12, 25, 23, 0)
    add(session, "out", 200, 2026, 11, 25, 23, 59)   # tanggal yang sama ikut sampai akhir hari
    add(session, "out", 900, 2026, 11, 26, 0, 0)
    add(session, "in", 50, 2026, 10, 31, 23, 59)
    got = ledger.current_month(session, wib_ts(datetime(2026, 12, 25, 8)))
    assert got == {"month": "2026-12", "day": 25, "days": 31, "in": 1000, "out": 300, "net": 700, "count": 2,
                   "prev": {"in": 0, "out": 200, "net": -200}}


@pytest.mark.parametrize("now, last, month", [((2027, 1, 5), (2026, 12, 4), "2027-01"), ((2027, 3, 31), (2027, 2, 28), "2027-03")])
def test_january_and_shorter_months(session, now, last, month):
    add(session, "out", 70, *last, 12)
    add(session, "out", 5, now[0], now[1], 1, 0, 0)   # tidak ikut terhitung di bulan lalu
    got = ledger.current_month(session, wib_ts(datetime(*now, 9)))
    assert (got["month"], got["out"], got["prev"]["out"]) == (month, 5, 70)


def test_summary_has_the_current_month_for_any_year(client):
    a, b = (client.get(f"/api/summary?year={y}").json()["current"] for y in (2020, 2026))
    assert a == b and a["count"] == 0

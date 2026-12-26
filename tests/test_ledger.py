from dataclasses import replace
from datetime import datetime

import pytest

from cashflow import ledger
from cashflow.ledger import TxInput
from cashflow.models import Transaction
from cashflow.timeutil import month_range, wib_datetime, wib_ts, year_range
from conftest import NOW


def at(*parts):
    return wib_ts(datetime(*parts))


def test_wib_helpers():
    assert at(2026, 12, 25, 13, 0) == NOW
    assert wib_datetime(NOW) == datetime(2026, 12, 25, 13, 0)
    assert month_range(2026, 12) == (at(2026, 12, 1), at(2027, 1, 1))
    assert month_range(2026, 2) == (at(2026, 2, 1), at(2026, 3, 1))
    assert year_range(2026) == (at(2026, 1, 1), at(2027, 1, 1))


def test_new_year_uses_wib(session):
    ts = at(2027, 1, 1, 0, 30)   # masih 31 Des 2026 di UTC
    ledger.create(session, TxInput("out", ts, "taksi", 50_000), now=ts)
    assert len(ledger.list_month(session, 2027, 1)) == 1
    assert ledger.list_month(session, 2026, 12) == []
    assert ledger.year_summary(session, 2026, ts)["totals"]["out"] == 0
    assert ledger.year_summary(session, 2027, ts)["months"][0]["out"] == 50_000


def test_month_edges(session):
    for ts, name in ((at(2026, 12, 1), "awal"), (at(2027, 1, 1) - 1, "akhir"), (at(2027, 1, 1), "lewat")):
        ledger.create(session, TxInput("out", ts, name, 1), now=NOW)
    assert [t.description for t in ledger.list_month(session, 2026, 12)] == ["akhir", "awal"]


def test_year_summary(session):
    ledger.create(session, TxInput("in", at(2026, 12, 25, 9), "gaji", 1_000_000, 30_000, "pajak"), now=NOW)
    ledger.create(session, TxInput("out", at(2026, 12, 25, 10), "transfer", 10_000, 1_000, "admin"), now=NOW)
    r = ledger.year_summary(session, 2026, NOW)
    assert r["year"] == 2026
    assert r["totals"] == {"in": 970_000, "out": 11_000, "net": 959_000}
    assert len(r["months"]) == 12
    assert r["months"][11] == {"month": 12, "in": 970_000, "out": 11_000, "net": 959_000, "count": 2}
    assert r["months"][0] == {"month": 1, "in": 0, "out": 0, "net": 0, "count": 0}
    assert r["years"] == [2026]


def test_years_have_data_or_are_current(session):
    ledger.create(session, TxInput("out", at(2023, 5, 1), "lama", 1), now=NOW)
    assert ledger.year_summary(session, 2023, NOW)["years"] == [2026, 2023]


def test_validate():
    def v(*a):
        return ledger.validate(TxInput(*a))
    assert v("in", NOW, "gaji", 100, 101) == ["Potongan tidak boleh melebihi nilai"]
    assert v("in", NOW, "gaji", 100, 100) == []
    assert v("out", NOW, "x", 100, 101) == []
    assert v("out", NOW, "x", 0) == ["Nilai harus lebih dari 0"]
    assert v("out", NOW, None, 1) == ["Keterangan wajib diisi"]
    assert v("out", NOW, " ", 1) == ["Keterangan wajib diisi"]
    assert v("out", NOW, "x", 1, -1) == ["Potongan tidak boleh negatif"]
    assert v("lain", NOW, "x", 1) == ["Tipe harus pemasukan atau pengeluaran"]
    assert v("out", NOW, "x" * 256, 1) == ["Keterangan maksimal 255 karakter"]
    assert v("out", NOW, "x", 1, 1, "y" * 256) == ["Keterangan potongan maksimal 255 karakter"]
    assert v("out", NOW, "x", 10**12) == ["Nilai maksimal Rp 999.999.999.999"]
    assert v("out", NOW, "x", 1, 10**12) == ["Potongan maksimal Rp 999.999.999.999"]
    assert v("out", 0, "x", 1) == ["Waktu harus antara tahun 2000 dan 2099"]
    for bad in (None, 1.5, True, "100"):
        assert v("out", NOW, "x", bad) == ["Nilai harus bilangan bulat"]


def test_invalid_is_never_stored(session):
    with pytest.raises(ValueError, match="Nilai harus lebih dari 0"):
        ledger.create(session, TxInput("out", NOW, "x", 0), now=NOW)
    assert session.query(Transaction).count() == 0


def test_create_trims_and_does_not_commit(session):
    t = ledger.create(session, TxInput("out", NOW, "  kopi ", 5, 0, " admin "), now=NOW)
    assert (t.description, t.deduction_note) == ("kopi", None)   # catatan tanpa potongan dibuang
    session.rollback()
    assert session.query(Transaction).count() == 0


def test_update_and_delete(session):
    tx = TxInput("out", NOW, "kopi", 5_000)
    t = ledger.create(session, tx, now=NOW)
    ledger.update(session, t.id, replace(tx, amount=6_000, deduction=500, deduction_note="admin"), now=NOW + 9)
    assert (t.amount, t.deduction, t.deduction_note, t.created_ts, t.updated_ts) == (6_000, 500, "admin", NOW, NOW + 9)
    with pytest.raises(ValueError):
        ledger.update(session, t.id, replace(tx, amount=0), now=NOW)
    assert t.amount == 6_000
    ledger.delete(session, t.id)
    assert session.query(Transaction).count() == 0
    with pytest.raises(ledger.NotFound):
        ledger.delete(session, 999)
    with pytest.raises(ledger.NotFound):
        ledger.update(session, 999, tx, now=NOW)


def test_category_totals_add_up_to_the_months(session):
    for tx in (TxInput("in", at(2026, 1, 5), "gaji", 1_000_000, 30_000, "pajak", 3), TxInput("out", at(2026, 1, 6), "beras", 90_000, 1_000, None, 1),
               TxInput("out", at(2026, 1, 7), "game", 50_000, category_id=2), TxInput("out", at(2026, 1, 8), "lama", 7_000),
               TxInput("out", at(2026, 12, 31, 23, 59), "kopi", 20_000, category_id=2), TxInput("out", at(2027, 1, 1), "lewat", 1, category_id=1)):
        ledger.create(session, tx, now=NOW)
    r = ledger.year_summary(session, 2026, NOW)
    assert [(c["id"], c["name"]) for c in r["categories"]] == [(1, "Living"), (2, "Playing"), (3, "Saving"), (None, "Tanpa kategori")]
    by_id = {c["id"]: c for c in r["categories"]}
    assert (by_id[1]["out"][0], by_id[2]["out"][0], by_id[2]["out"][11], by_id[None]["out"][0]) == (91_000, 50_000, 20_000, 7_000)
    assert by_id[3]["in"][0] == 970_000 and by_id[3]["out"] == [0] * 12
    for m in r["months"]:
        for way in ("in", "out"):
            assert sum(c[way][m["month"] - 1] for c in r["categories"]) == m[way]


def test_only_categories_used_that_year_are_listed(session):
    ledger.create(session, TxInput("out", at(2026, 1, 6), "beras", 90_000, category_id=1), now=NOW)
    assert [c["id"] for c in ledger.year_summary(session, 2026, NOW)["categories"]] == [1]
    assert ledger.year_summary(session, 2025, NOW)["categories"] == []


def test_category_is_stored_by_every_way_in(session):
    tx = TxInput("out", NOW, "kopi", 5_000, category_id=2)
    t = ledger.create(session, tx, now=NOW)
    ledger.create_many(session, [replace(tx, category_id=3), replace(tx, category_id=None)], now=NOW)
    assert [r.category_id for r in session.query(Transaction).order_by(Transaction.id)] == [2, 3, None]
    ledger.update(session, t.id, replace(tx, category_id=1), now=NOW)
    assert t.category_id == 1

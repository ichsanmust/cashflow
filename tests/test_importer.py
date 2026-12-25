from datetime import datetime

import pytest

from cashflow import importer, ledger
from cashflow.importer import commit, guess_columns, guess_order, plan, read
from cashflow.models import Transaction
from cashflow.timeutil import wib_ts
from conftest import NOW

CSV = ("Timestamp,Tipe,Keterangan,Nilai\n25/12/2026 9:05:00,Pengeluaran,Kopi,25.000\n"
       "25/12/2026 9:05:00,Pengeluaran,Kopi,25.000\n,Pemasukan,Gaji,1000000\n")
COLS = {"time": 0, "type": 1, "description": 2, "amount": 3}
FULL = {**COLS, "deduction": 4, "deduction_note": 5}


def at(*parts):
    return wib_ts(datetime(*parts))


def one(session, *cells, order="dmy", columns=FULL):
    p = plan(session, "a,b,c,d,e,f\n" + ",".join(f'"{c}"' for c in cells) + "\n", columns, order)
    return p.ready[0] if p.ready else p.bad[0][1]


def test_plan(session):
    p = plan(session, CSV, COLS, "dmy")
    assert len(p.ready) == 2 and p.bad == [(4, "Waktu kosong")]   # nomor baris seperti di spreadsheet
    t = p.ready[0]
    assert (t.tx_type, t.occurred_ts, t.description, t.amount, t.deduction) == ("out", at(2026, 12, 25, 9, 5), "Kopi", 25_000, 0)


def test_commit_and_reimport_adds_nothing(session):
    assert commit(session, plan(session, CSV, COLS, "dmy"), NOW) == 2
    session.rollback()   # sudah tersimpan
    assert [t.created_ts for t in session.query(Transaction)] == [NOW, NOW]
    p = plan(session, CSV, COLS, "dmy")
    assert p.ready == [] and p.existing == 2


def test_reimport_with_new_rows_adds_only_those(session):
    commit(session, plan(session, CSV, COLS, "dmy"), NOW)
    row = "25/12/2026 9:05:00,Pengeluaran,Kopi,25.000\n"
    p = plan(session, CSV + row + "26/12/2026,Masuk,Jual,5000\n", COLS, "dmy")
    assert p.existing == 2 and [t.description for t in p.ready] == ["Kopi", "Jual"]


def test_same_row_is_recognised_without_its_deduction(session):
    """Kolom potongan baru dicocokkan belakangan, atau potongannya diubah di web: tetap transaksi yang sama."""
    text = "a,b,c,d,e,f\n25/12/2026,Masuk,Gaji,1000000,30000,pajak\n"
    commit(session, plan(session, text, COLS, "dmy"), NOW)
    p = plan(session, text, FULL, "dmy")
    assert p.ready == [] and p.existing == 1


@pytest.mark.parametrize("raw", ["1.5", "12.5", "0.5", "25,5", "1,250.5", "Rp 12.5", "12.5,-"])
def test_fraction_is_not_rounded(session, raw):   # 12.500 di sheet berbahasa Inggris bisa terekspor sebagai 12.5
    assert "pecahan" in one(session, "25/12/2026", "Masuk", "x", raw)
    assert "pecahan" in one(session, "25/12/2026", "Masuk", "x", "50000", raw)


@pytest.mark.parametrize("raw,want", [("25000.00", 25_000), ("1,5jt", 1_500_000), ("25.000,00", 25_000), ("25,000", 25_000)])
def test_whole_amounts_still_read(session, raw, want):
    assert one(session, "25/12/2026", "Masuk", "x", raw).amount == want


def warn(session, *dates, order="dmy", amount="5000"):
    return plan(session, "a,b,c,d\n" + "".join(f"{d},Masuk,x,{amount}\n" for d in dates), COLS, order).warnings


def test_date_order_warnings(session):
    assert warn(session, "25/12/2026", "03/04/2026", "2026-12-25") == []
    w, = warn(session, "25/12/2026", "03/04/2026", "12/25/2026", "12/26/2026")
    assert "2 tanggal" in w and "baris 4" in w and "bulan/hari" in w
    w, = warn(session, "25/12/2026", "12/25/2026", order="mdy")
    assert "1 tanggal" in w and "baris 2" in w and "hari/bulan" in w
    w, = warn(session, "03/04/2026")
    assert "tidak bisa dipastikan" in w
    assert warn(session, "2026-12-25") == [] == warn(session, "05/05/2026")


def test_tiny_amounts_warn(session):
    w, = warn(session, "25/12/2026", "26/12/2026", amount="25")
    assert "2 baris" in w and "Rp 25" in w and "baris 2" in w


def test_extra_cells_make_the_row_bad(session):
    p = plan(session, "a,b,c,d\n25/12/2026,Keluar,x,25,000\n25/12/2026,Keluar,x,5000,,\n", COLS, "dmy")
    assert len(p.ready) == 1 and p.bad[0][0] == 2 and "kolom" in p.bad[0][1]


def test_commit_is_all_or_nothing(session):
    p = plan(session, CSV, COLS, "dmy")
    p.ready[1].amount = 0
    with pytest.raises(ValueError):
        commit(session, p, NOW)
    session.commit()
    assert session.query(Transaction).count() == 0


def test_date_order(session):
    assert one(session, "03/04/2026", "Masuk", "x", "1").occurred_ts == at(2026, 4, 3, 12, 0)
    assert one(session, "03/04/2026", "Masuk", "x", "1", order="mdy").occurred_ts == at(2026, 3, 4, 12, 0)
    assert "Waktu tidak dikenali" in one(session, "25/12/2026", "Masuk", "x", "1", order="mdy")


@pytest.mark.parametrize("raw,want", [
    ("2026-12-25", (2026, 12, 25, 12, 0)), ("2026-12-25 08:15:30", (2026, 12, 25, 8, 15, 30)),
    ("2026-12-25T08:15", (2026, 12, 25, 8, 15)), ("25-12-26 9.05", (2026, 12, 25, 9, 5)),
    ("25/12/2026 9.05.07", (2026, 12, 25, 9, 5, 7)), ("25/12/2026 9:05:00 PM", (2026, 12, 25, 21, 5)),
    ("25/12/2026 12:05 AM", (2026, 12, 25, 0, 5)), ("1/1/2027 0:30", (2027, 1, 1, 0, 30))])
def test_time_formats(session, raw, want):
    assert one(session, raw, "Masuk", "x", "1").occurred_ts == at(*want)


@pytest.mark.parametrize("sep", [";", "\t", ","])
def test_separators_and_bom(session, sep):
    p = plan(session, "\ufeff" + CSV.replace(",", sep), COLS, "dmy")
    assert len(p.ready) == 2


def test_amounts_types_and_deduction(session):
    t = one(session, "25/12/2026", " MASUK ", "Gaji", "Rp1.000.000", "30.000", "pajak")
    assert (t.tx_type, t.amount, t.deduction, t.deduction_note) == ("in", 1_000_000, 30_000, "pajak")
    assert one(session, "25/12/2026", "keluar", "x", "Rp10.000", "-", "").deduction == 0
    assert one(session, "25/12/2026", "Pemasukan", "x", "25000", "", "").amount == 25_000


@pytest.mark.parametrize("cells,word", [
    (("kemarin", "Masuk", "x", "1"), "Waktu"), (("25/12/2026", "", "x", "1"), "Tipe kosong"),
    (("25/12/2026", "Transfer", "x", "1"), "Tipe"), (("25/12/2026", "Masuk", "", "1"), "Keterangan"),
    (("25/12/2026", "Masuk", "x", ""), "Nilai kosong"), (("25/12/2026", "Masuk", "x", "-5"), "Nilai"),
    (("25/12/2026", "Masuk", "x", "0"), "Nilai"), (("25/12/1926", "Masuk", "x", "1"), "Waktu"),
    (("25/12/2026", "Masuk", "x", "1", "abc"), "Potongan"), (("25/12/2026", "Masuk", "x", "1", "5"), "Potongan"),
    (("25/12/2026", "Masuk", "x" * 256, "1"), "255"), (("25/12/2026",), "Tipe kosong; Keterangan")])
def test_bad_rows_say_why(session, cells, word):
    assert word in one(session, *cells)


def test_blank_and_multiline_rows_keep_spreadsheet_numbers(session):
    text = 'a,b,c,d\n25/12/2026,Masuk,"dua\nbaris",5\n\n,,,\n25/12/2026,Masuk,x,abc\n'
    p = plan(session, text, COLS, "dmy")
    assert p.ready[0].description == "dua baris" and [n for n, _ in p.bad] == [5]


def test_guess_columns():
    assert guess_columns(["Timestamp", "Tipe", "Keterangan", "Nilai", "Potongan", "Keterangan Potongan"]) == dict(
        time=0, type=1, description=2, amount=3, deduction=4, deduction_note=5)
    assert guess_columns(["Stempel waktu", "Waktu", "Tipe (Pemasukan / Pengeluaran)", "nilai (Rp)", "KETERANGAN"]) == dict(
        time=1, type=2, description=4, amount=3, deduction=None, deduction_note=None)
    for form_time in ("Timestamp", "Stempel waktu", "Cap waktu"):
        for real in ("Tanggal Transaksi", "Waktu transaksi", "Tanggal"):
            assert guess_columns([form_time, real])["time"] == 1
        assert guess_columns([form_time, "x"])["time"] == 0
    assert guess_columns(["Timestamp (WIB)", "x"])["time"] == 0
    assert set(guess_columns(["a", "b"]).values()) == {None}


def test_guess_order():
    assert guess_order(["", "03/04/2026", "12/25/2026"]) == "mdy"
    assert guess_order(["03/04/2026"]) == "dmy" == guess_order(["25/12/2026"]) == guess_order(["2026-12-25"])


@pytest.mark.parametrize("text", ["", "\n\n", "satu kolom\n1\n"])
def test_read_rejects(text):
    with pytest.raises(ValueError):
        read(text)


@pytest.mark.parametrize("columns", [{}, {**COLS, "amount": None}, {**COLS, "amount": 9}, {**COLS, "amount": -1},
                                     {**COLS, "amount": True}, {**COLS, "amount": 2}])
def test_bad_columns(session, columns):
    with pytest.raises(ValueError):
        plan(session, CSV, columns, "dmy")


def test_bad_order(session):
    with pytest.raises(ValueError):
        plan(session, CSV, COLS, "ymd")


def test_mixed_notes_are_sent_together(session):
    from sqlalchemy import event
    text = "a,b,c,d,e,f\n" + "".join(f"25/12/2026,Masuk,x{i},50,{'5,pajak' if i % 2 else ','}\n" for i in range(50))
    p, seen = plan(session, text, FULL, "dmy"), []
    event.listen(session.get_bind(), "before_cursor_execute", lambda *a: seen.append(a[2]))
    commit(session, p, NOW)
    assert len([q for q in seen if q.startswith("INSERT")]) == 1
    assert session.query(Transaction).filter_by(deduction_note=None).count() == 25


def test_large_file_is_quick(session):
    text = "a,b,c,d\n" + "".join(f"25/12/2026 9:05,Masuk,x{i},{i + 1}\n" for i in range(5000))
    assert commit(session, plan(session, text, COLS, "dmy"), NOW) == 5000
    assert ledger.totals(session.query(Transaction))["in"] == sum(range(1, 5001))
    assert importer.plan(session, text, COLS, "dmy").existing == 5000

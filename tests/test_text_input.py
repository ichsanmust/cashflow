from datetime import datetime

import pytest

from cashflow.bot.text_input import parse, parse_deduction, parse_when
from cashflow.ledger import TxInput
from cashflow.timeutil import wib_ts
from conftest import NOW


def at(*parts):
    return wib_ts(datetime(*parts))


CUR = at(2026, 12, 25, 9, 0)


@pytest.mark.parametrize("text,want", [
    ("keluar 25rb makan siang", ("out", 25_000, "makan siang", 0, None)),
    ("masuk 1jt gaji potongan 30rb pajak", ("in", 1_000_000, "gaji", 30_000, "pajak")),
    ("keluar 10.000 transfer admin 1000", ("out", 10_000, "transfer", 1_000, "admin")),
    ("Keluar Rp 25 rb kopi", ("out", 25_000, "kopi", 0, None)),
    ("keluar 50rb bayar admin kantor", ("out", 50_000, "bayar admin kantor", 0, None)),
    ("PENGELUARAN 1,5jt\n sewa   kos", ("out", 1_500_000, "sewa kos", 0, None)),
    ("pemasukan 100.000,- jual buku", ("in", 100_000, "jual buku", 0, None)),
    ("keluar 25 kopi", ("out", 25, "kopi", 0, None)),
    ("keluar 10rb transfer admin 1rb bank", ("out", 10_000, "transfer", 1_000, "bank")),
    ("masuk 5jt gaji potongan 200rb", ("in", 5_000_000, "gaji", 200_000, None))])
def test_text(text, want):
    tx_type, amount, description, deduction, note = want
    assert parse(text, NOW) == TxInput(tx_type, NOW, description, amount, deduction, note)


@pytest.mark.parametrize("text", [
    "", "halo", "keluar", "keluar makan 25rb", "keluar 25rb", "keluar 25 rb", "masuk 1.250jt gaji", "keluar 0 kopi",
    "keluar -5rb kopi", "keluarga 25rb makan", "keluar 25rb5 kopi", "/start", "keluar 25rb admin 1000"])
def test_text_unknown(text):
    assert parse(text, NOW) is None


def test_long_description_is_cut():
    assert len(parse("keluar 1rb " + "x" * 400, NOW).description) == 255


@pytest.mark.parametrize("text,want", [
    ("24/12/2026 18:30", (2026, 12, 24, 18, 30)), ("24/12", (2026, 12, 24, 12, 0)),
    ("18.30", (2026, 12, 25, 18, 30)), ("7:05", (2026, 12, 25, 7, 5)), ("1-2-26", (2026, 2, 1, 12, 0)),
    ("24/12 18.30", (2026, 12, 24, 18, 30))])
def test_parse_when(text, want):
    assert parse_when(text, CUR, NOW) == at(*want)


def test_date_without_year_is_the_latest_past_one():
    january = at(2027, 1, 2, 10, 0)
    assert parse_when("24/12", january, january) == at(2026, 12, 24, 12, 0)
    assert parse_when("3/1", january, january) == at(2027, 1, 3, 12, 0)   # besok masih wajar


@pytest.mark.parametrize("text", ["", "kemarin", "31/2/2026", "25:00", "12/13/2026", "24/12/1999", "24/12/2026 x", "2512"])
def test_parse_when_rejects(text):
    with pytest.raises(ValueError, match="25/12/2026 18:30"):
        parse_when(text, CUR, NOW)


def test_parse_deduction():
    assert parse_deduction("30rb pajak dan BPJS") == (30_000, "pajak dan BPJS")
    assert parse_deduction("30.000") == (30_000, None)
    assert parse_deduction("0") == (0, None) == parse_deduction("-")
    for bad in ("", "pajak", "pajak 30rb", "1.250jt"):
        with pytest.raises(ValueError):
            parse_deduction(bad)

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
    ("keluar 50rb K-24 obat", ("out", 50_000, "K-24 obat", 0, None)),
    ("keluar 500 permen", ("out", 500, "permen", 0, None)),
    ("keluar 25.000 rupiah parkir", ("out", 25_000, "parkir", 0, None)),
    ("keluar 50rb 2 kopi", ("out", 50_000, "2 kopi", 0, None)),
    ("keluar 1jt transfer bca biaya admin 2500", ("out", 1_000_000, "transfer bca", 2_500, "admin")),
    ("keluar 500rb bayar admin 2 orang", ("out", 500_000, "bayar admin 2 orang", 0, None)),
    ("keluar 500rb bayar admin 100 orang", ("out", 500_000, "bayar admin 100 orang", 0, None)),
    ("keluar 10rb transfer admin 500 bank", ("out", 10_000, "transfer", 500, "bank")),
    ("keluar 10rb transfer admin 2500 bulan ini", ("out", 10_000, "transfer", 2_500, "bulan ini")),
    ("keluar 10rb transfer admin 500 bulan ini", ("out", 10_000, "transfer", 500, "bulan ini")),
    ("masuk 5jt gaji potongan 500 paket data", ("in", 5_000_000, "gaji", 500, "paket data")),
    ("keluar 10rb transfer admin 500 orang tua", ("out", 10_000, "transfer", 500, "orang tua")),
    ("keluar 25000 500 gram gula", ("out", 25_000, "500 gram gula", 0, None)),
    ("keluar 200rb sewa admin 12 bulan", ("out", 200_000, "sewa admin 12 bulan", 0, None)),
    ("keluar 75rb baju potongan 20 persen", ("out", 75_000, "baju potongan 20 persen", 0, None)),
    ("keluar 10rb transfer admin 1rb bank", ("out", 10_000, "transfer", 1_000, "bank")),
    ("masuk 5jt gaji potongan 200rb", ("in", 5_000_000, "gaji", 200_000, None))])
def test_text(text, want):
    tx_type, amount, description, deduction, note = want
    assert parse(text, NOW) == TxInput(tx_type, NOW, description, amount, deduction, note)


@pytest.mark.parametrize("text", [
    "", "halo", "keluar", "keluar makan 25rb", "keluar 25rb", "keluar 25 rb", "masuk 1.250jt gaji", "keluar 0 kopi",
    "keluar -5rb kopi", "keluarga 25rb makan", "keluar 25rb5 kopi", "/start", "keluar 25rb admin 1000",
    "keluar 2 kopi 30rb", "keluar 5 x 10rb es", "keluar 1 juta 500 ribu laptop", "keluar 25 000 kopi", "keluar 25 kopi", "keluar 25 500 gram gula", "keluar 25000 500 kopi",
    "keluar 1250 000 paket internet", "keluar 1500 000 unit laptop", "keluar 25000 000 unit mobil", "keluar 1250 500 paket internet",
    "keluar 25 ribuan kopi", "keluar 12 desember 50rb bensin", "keluar 500 permen 2rb", "keluar 25000 rupiah",
    "keluar 25rb rupiah", "masuk 5jt gaji potongan 200rb pajak admin 5rb", "masuk 5jt gaji potongan pajak 30rb",
    "masuk 5jt gaji potongan: 30rb", "masuk 5jt gaji potongan pajak 30000", "keluar 50rb topup admin: 2500"])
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

"""Membaca pesan yang diketik pemilik: transaksi manual dan isian saat mengubah kartu. Aturan biasa, tanpa AI."""
from __future__ import annotations

import re
from datetime import datetime

from cashflow.ledger import MAX_YEAR, MIN_YEAR, TEXT_MAX, TxInput
from cashflow.money import parse_amount
from cashflow.timeutil import wib_datetime, wib_ts

EXAMPLES = ("keluar 25rb makan siang\n"
            "masuk 1jt gaji potongan 30rb pajak\n"
            "keluar 10.000 transfer admin 1000")
WHEN_HELP = "Waktu tidak dikenali. Contoh: 25/12/2026 18:30, 25/12, atau 18:30"
DEDUCTION_HELP = "Potongan tidak dikenali. Contoh: 30rb pajak, atau 0 untuk menghapus"

_TYPES = {"masuk": "in", "pemasukan": "in", "keluar": "out", "pengeluaran": "out"}
_UNIT = r"(?:rb|ribu|k|jt|juta)\b"
_AMOUNT = r"(?:(?:rp\.?|idr)\s*)?[0-9](?:[0-9.,]*[0-9])?(?:[.,]-)?(?:\s*" + _UNIT + r")?(?:\s*rupiah\b)?"
_TX = re.compile(rf"({'|'.join(_TYPES)})\s+({_AMOUNT})\s+(.+)", re.IGNORECASE)
_MIN_BARE = 100   # "25" tanpa satuan hampir pasti bukan Rp 25
# jelas uang: ada satuan atau pemisah ribuan
_MONEY = rf"[0-9][0-9.,]*\s*{_UNIT}|[0-9]{{1,3}}(?:[.,][0-9]{{3}})+\b"
_HAS_MONEY = re.compile(_MONEY, re.IGNORECASE)
# sisa nominal yang terpotong di awal keterangan: "1 juta 500 ribu", "25 000", "25 ribuan"
_CUT_AMOUNT = re.compile(rf"(?:{_MONEY}|{_UNIT}(?!-)|rupiah\b|ribuan\b|jutaan\b)", re.IGNORECASE)
_CUT_GROUP = re.compile(r"[0-9]{3}\b")
# angka di depan kata ini jumlah barang, bukan rupiah: "500 gram gula", "bayar admin 100 orang"
_COUNTED = (r"(?:orang|org|persen|hari|minggu|bulan|tahun|jam|menit|kali|gram|gr|kg|kilo|ons|liter|ml|cc|meter|cm|km|"
            r"pcs|buah|biji|butir|lembar|unit|paket|pak|dus|box|botol|kaleng|bungkus|sachet|porsi|gelas|cup|watt|gb|mb)\b")
_COUNT_FIRST = re.compile(rf"[1-9][0-9]{{2}}\s+{_COUNTED}", re.IGNORECASE)
# hanya yang jelas bukan uang: "admin 500 bulan ini" tetap admin Rp 500
_COUNT_WORD = re.compile(r"(?:orang(?!\s+tua)|org|persen)\b", re.IGNORECASE)
_DEDUCTION = re.compile(rf"(.+)\s(potongan|admin)\s+({_AMOUNT})(?:\s+(.+))?", re.IGNORECASE)
_DEDUCTION_WORD = re.compile(rf"\b(?:potongan|admin)\b(?:.*?(?:{_MONEY}|[0-9]{{5,}})|\s*[:=]\s*[0-9])", re.IGNORECASE)
_ONLY_DEDUCTION = re.compile(rf"(potongan|admin)\s+{_AMOUNT}(?:\s.*)?", re.IGNORECASE)
_BIAYA = re.compile(r"\s+biaya$", re.IGNORECASE)
_AMOUNT_NOTE = re.compile(rf"({_AMOUNT})(?:\s+(.+))?", re.IGNORECASE)
_WHEN = re.compile(r"(?:([0-9]{1,2})[/-]([0-9]{1,2})(?:[/-]([0-9]{4}|[0-9]{2}))?)?\s*(?:([0-9]{1,2})[:.]([0-9]{2}))?")


def clean(text: str) -> str:
    """Satu baris, spasi dirapikan."""
    return " ".join(text.split())


def _bare(amount: str) -> bool:
    """Angka saja, tanpa satuan atau pemisah ribuan."""
    return not _HAS_MONEY.search(amount)


def _cut(amount: str, description: str) -> bool:
    """"25 000 kopi" dan "1250 000 paket": nominalnya terpotong spasi. "25000 500 gram gula" tidak."""
    return bool(_CUT_GROUP.match(description)) and not (parse_amount(amount) >= 10_000 and _COUNT_FIRST.match(description))


def _is_count(amount: str, after: str | None) -> bool:
    """"admin 2 orang", "admin 100 orang", dan "potongan 20 persen" bukan nominal."""
    if not _bare(amount):
        return False
    value = parse_amount(amount)
    return value < _MIN_BARE or (value < 1000 and bool(_COUNT_WORD.match(after or "")))


def parse(text: str, now: int) -> TxInput | None:
    """'keluar 25rb makan siang' -> TxInput; None bila formatnya tidak dikenali atau nominalnya meragukan."""
    m = _TX.fullmatch(clean(text))
    if not m or _ONLY_DEDUCTION.fullmatch(m[3]) or _CUT_AMOUNT.match(m[3]):
        return None
    description, deduction, note = m[3], 0, None
    try:
        amount = parse_amount(m[2])
        if _bare(m[2]) and (amount < _MIN_BARE or _cut(m[2], description)):
            return None
        d = _DEDUCTION.fullmatch(description)
        if d and not _is_count(d[3], d[4]):
            description, deduction = d[1], parse_amount(d[3])
            if d[2].lower() == "admin":
                description = _BIAYA.sub("", description)
            note = d[4] or ("admin" if d[2].lower() == "admin" else None)
    except ValueError:
        return None
    if amount == 0 or _DEDUCTION_WORD.search(description):   # potongan kedua, atau "potongan pajak 30rb"
        return None
    if _bare(m[2]) and amount < 1000 and _HAS_MONEY.search(description):   # "500 permen 2rb": yang mana nilainya?
        return None
    return TxInput(_TYPES[m[1].lower()], now, description[:TEXT_MAX].strip(), amount, deduction,
                   note[:TEXT_MAX].strip() if note else None)


def parse_deduction(text: str) -> tuple[int, str | None]:
    """'30rb pajak' -> (30000, 'pajak'); '0' atau '-' menghapus potongan."""
    text = clean(text)
    if text == "-":
        return 0, None
    m = _AMOUNT_NOTE.fullmatch(text)
    if not m:
        raise ValueError(DEDUCTION_HELP)
    return parse_amount(m[1]), (m[2] or "")[:TEXT_MAX].strip() or None


def parse_when(text: str, current: int, now: int) -> int:
    """Tanggal (hari/bulan[/tahun]), jam, atau keduanya. Jam saja memakai tanggal `current`; tanggal saja memakai
    12:00; tanggal tanpa tahun berarti yang terakhir lewat dilihat dari `now`."""
    m = _WHEN.fullmatch(clean(text))
    if not m or not (m[1] or m[4]):
        raise ValueError(WHEN_HELP)
    day, month, year, hour, minute = m.groups()
    try:
        if day is None:
            return wib_ts(wib_datetime(current).replace(hour=int(hour), minute=int(minute), second=0))
        clock = (int(hour), int(minute)) if hour else (12, 0)
        if year is None:
            this_year = wib_datetime(now).year
            ts = wib_ts(datetime(this_year, int(month), int(day), *clock))
            return ts if ts <= now + 2 * 86400 else wib_ts(datetime(this_year - 1, int(month), int(day), *clock))
        full = int(year) + (2000 if len(year) == 2 else 0)
        if not MIN_YEAR <= full <= MAX_YEAR:
            raise ValueError
        return wib_ts(datetime(full, int(month), int(day), *clock))
    except ValueError:
        raise ValueError(WHEN_HELP) from None

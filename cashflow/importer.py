"""Impor CSV dari spreadsheet lama. Rencana dihitung dulu tanpa menulis apa pun; mengimpor file yang sama lagi
tidak menggandakan data."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from cashflow import ledger
from cashflow.bot.text_input import clean
from cashflow.ledger import TxInput
from cashflow.models import Transaction
from cashflow.money import parse_amount
from cashflow.timeutil import wib_ts

FIELDS = {"time": "Waktu", "type": "Tipe", "description": "Keterangan", "amount": "Nilai", "deduction": "Potongan",
          "deduction_note": "Keterangan potongan"}
REQUIRED = ("time", "type", "description", "amount")
_TYPES = {"masuk": "in", "pemasukan": "in", "keluar": "out", "pengeluaran": "out"}
# urutan menentukan pilihan bila beberapa judul cocok: "Waktu" lebih dipercaya daripada cap waktu Google Form
_NAMES = {"time": ("waktu", "tanggal", "tgl", "date", "timestamp"), "type": ("tipe", "jenis", "type"),
          "description": ("keterangan", "deskripsi", "description"), "amount": ("nilai", "nominal", "jumlah", "amount")}
_CLOCK = r"(?:[T\s]+([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))?\s*([ap]m)?)?"
_DATE = re.compile(r"([0-9]{1,2})[/.-]([0-9]{1,2})[/.-]([0-9]{4}|[0-9]{2})" + _CLOCK, re.IGNORECASE)
_ISO = re.compile(r"([0-9]{4})[/-]([0-9]{1,2})[/-]([0-9]{1,2})" + _CLOCK, re.IGNORECASE)


@dataclass
class ImportPlan:
    ready: list[TxInput]
    bad: list[tuple[int, str]]   # nomor baris di spreadsheet, alasan
    existing: int                # baris yang sudah tercatat


def read(text: str) -> tuple[list[str], list[list[str]]]:
    """Judul kolom dan baris data. Baris kosong tetap ada supaya nomor barisnya sama dengan di spreadsheet."""
    text = text.removeprefix("\ufeff")
    first = text.split("\n", 1)[0]
    try:
        rows = list(csv.reader(io.StringIO(text, newline=""), delimiter=max(",;\t", key=first.count)))
    except csv.Error:
        raise ValueError("File ini tidak bisa dibaca sebagai CSV") from None
    if not rows or len(rows[0]) < 2:
        raise ValueError("Baris pertama harus berisi judul kolom, misalnya Waktu, Tipe, Keterangan, Nilai")
    return [clean(h) for h in rows[0]], rows[1:]


def guess_columns(headers: list[str]) -> dict:
    """Isian -> nomor kolom, atau None bila tidak ditemukan."""
    words = [re.findall(r"[a-z]+", h.lower()) for h in headers]
    out = dict.fromkeys(FIELDS)
    for i, w in enumerate(words):
        if {"potongan", "admin"} & set(w):
            field = "deduction_note" if {"keterangan", "ket", "catatan"} & set(w) else "deduction"
            if out[field] is None:
                out[field] = i
    used = {i for i in out.values() if i is not None}
    for field, names in _NAMES.items():
        exact = [i for name in names for i, w in enumerate(words) if w == [name]]
        partial = [i for name in names for i, w in enumerate(words) if name in w]
        out[field] = next((i for i in exact + partial if i not in used), None)
        used.add(out[field])
    return out


def guess_order(values: list[str]) -> str:
    """'mdy' hanya bila ada tanggal yang mustahil dibaca hari/bulan."""
    for value in values:
        m = _DATE.fullmatch(value.strip())
        if m and int(m[2]) > 12 >= int(m[1]):
            return "mdy"
    return "dmy"


def _time(text: str, order: str) -> int:
    iso, m = _ISO.fullmatch(text), _DATE.fullmatch(text)
    try:
        if iso:
            year, month, day = int(iso[1]), int(iso[2]), int(iso[3])
        else:
            day, month = (int(m[1]), int(m[2])) if order == "dmy" else (int(m[2]), int(m[1]))
            year = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
        hour, minute, second, half = (iso or m).groups()[3:]
        if hour is None:
            return wib_ts(datetime(year, month, day, 12))
        hour = int(hour)
        if half:
            if not 1 <= hour <= 12:
                raise ValueError
            hour = hour % 12 + (12 if half.lower() == "pm" else 0)
        return wib_ts(datetime(year, month, day, hour, int(minute), int(second or 0)))
    except (ValueError, TypeError, OverflowError):   # TypeError: m kosong, tidak cocok sama sekali
        raise ValueError(f'Waktu tidak dikenali: "{text[:30]}"') from None


def _row(cell, order: str) -> tuple[TxInput | None, str]:
    """Satu baris menjadi transaksi, atau None beserta semua alasannya."""
    problems, tx = [], TxInput("", 0, cell("description"), 0, 0, cell("deduction_note") or None)

    def attempt(field: str, parse, required=True):
        text = cell(field)
        if not text:
            if required:
                problems.append(f"{FIELDS[field]} kosong")
            return 0
        try:
            return parse(text)
        except ValueError as e:
            message = str(e)
            problems.append(message if message.startswith(FIELDS[field]) else f"{FIELDS[field]}: {message}")
            return 0

    def tipe(text: str) -> str:
        if text.lower() not in _TYPES:
            raise ValueError(f'Tipe tidak dikenali: "{text[:30]}"')
        return _TYPES[text.lower()]

    tx.occurred_ts = attempt("time", lambda t: _time(t, order))
    tx.tx_type = attempt("type", tipe)
    attempt("description", str)
    tx.amount = attempt("amount", parse_amount)
    tx.deduction = attempt("deduction", lambda t: 0 if t == "-" else parse_amount(t), required=False)
    problems = problems or ledger.validate(tx)
    return (None, "; ".join(problems)) if problems else (tx, "")


def _check_columns(headers: list[str], columns: dict) -> None:
    missing = [FIELDS[f] for f in REQUIRED if columns.get(f) is None]
    if missing:
        raise ValueError(f"Pilih kolom untuk: {', '.join(missing)}")
    used = [i for f, i in columns.items() if f in FIELDS and i is not None]
    if any(type(i) is not int or not 0 <= i < len(headers) for i in used):
        raise ValueError("Pilihan kolom tidak sesuai dengan file ini")
    if len(set(used)) != len(used):
        raise ValueError("Satu kolom tidak boleh dipakai untuk dua isian")


def _key(t: TxInput | Transaction) -> tuple:
    return (t.tx_type, t.occurred_ts, t.description, t.amount, t.deduction, t.deduction_note if t.deduction else None)


def plan(s: Session, text: str, columns: dict, date_order: str) -> ImportPlan:
    if date_order not in ("dmy", "mdy"):
        raise ValueError("Pilih urutan tanggal: hari/bulan atau bulan/hari")
    headers, rows = read(text)
    _check_columns(headers, columns)
    good, bad = [], []
    for number, row in enumerate(rows, 2):
        if not any(c.strip() for c in row):
            continue

        def cell(field: str) -> str:
            i = columns.get(field)
            return clean(row[i]) if i is not None and i < len(row) else ""
        tx, why = _row(cell, date_order)
        if tx is None:
            bad.append((number, why))
        else:
            good.append(tx)
    # dihitung per jumlah: dua kopi yang persis sama di file tetap dua transaksi
    known: Counter = Counter()
    if good:
        times = [t.occurred_ts for t in good]
        known.update(map(_key, s.scalars(select(Transaction).where(
            Transaction.occurred_ts >= min(times), Transaction.occurred_ts <= max(times)))))
    ready = []
    for tx in good:
        if known[_key(tx)] > 0:
            known[_key(tx)] -= 1
        else:
            ready.append(tx)
    return ImportPlan(ready, bad, len(good) - len(ready))


def commit(s: Session, p: ImportPlan, now: int) -> int:
    """Semua baris siap masuk sekaligus, atau tidak ada yang masuk."""
    try:
        ledger.create_many(s, p.ready, now)
        s.commit()
    except Exception:
        s.rollback()
        raise
    return len(p.ready)

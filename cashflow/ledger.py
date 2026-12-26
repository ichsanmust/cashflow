"""Transaksi: periksa, simpan, ubah, hapus, daftar bulanan, dan resume tahunan.
Dipakai bersama oleh web, bot, dan impor. Tidak ada fungsi di sini yang commit; pemanggil yang commit."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import and_, insert, or_, select
from sqlalchemy.orm import Session

from cashflow.models import Category, Transaction
from cashflow.money import MAX_AMOUNT, format_rp, parse_amount, total
from cashflow.timeutil import month_range, wib_datetime, wib_ts, year_range

TEXT_MAX = 255
NO_CATEGORY = "Tanpa kategori"
MIN_YEAR, MAX_YEAR = 2000, 2099
_MIN_TS, _MAX_TS = year_range(MIN_YEAR)[0], year_range(MAX_YEAR)[1]


class NotFound(LookupError):
    """Transaksi dengan id itu tidak ada."""


@dataclass
class TxInput:
    tx_type: str                       # in | out
    occurred_ts: int
    description: str
    amount: int
    deduction: int = 0
    deduction_note: str | None = None
    category_id: int | None = None     # wajib tidaknya diperiksa pemanggil: impor boleh kosong


def _amount_problem(label: str, value, minimum: int, too_low: str) -> str | None:
    if type(value) is not int:         # bool dan float juga ditolak
        return f"{label} harus bilangan bulat"
    if value < minimum:
        return too_low
    if value > MAX_AMOUNT:
        return f"{label} maksimal {format_rp(MAX_AMOUNT)}"
    return None


def validate(tx: TxInput) -> list[str]:
    """Daftar masalah untuk ditampilkan ke pemilik; kosong berarti sah."""
    out = []
    if tx.tx_type not in ("in", "out"):
        out.append("Tipe harus pemasukan atau pengeluaran")
    if type(tx.occurred_ts) is not int or not _MIN_TS <= tx.occurred_ts < _MAX_TS:
        out.append(f"Waktu harus antara tahun {MIN_YEAR} dan {MAX_YEAR}")
    description = (tx.description or "").strip()
    if not description:
        out.append("Keterangan wajib diisi")
    elif len(description) > TEXT_MAX:
        out.append(f"Keterangan maksimal {TEXT_MAX} karakter")
    amount = _amount_problem("Nilai", tx.amount, 1, "Nilai harus lebih dari 0")
    deduction = _amount_problem("Potongan", tx.deduction, 0, "Potongan tidak boleh negatif")
    out += [p for p in (amount, deduction) if p]
    if not amount and not deduction and tx.tx_type == "in" and tx.deduction > tx.amount:
        out.append("Potongan tidak boleh melebihi nilai")
    if len((tx.deduction_note or "").strip()) > TEXT_MAX:
        out.append(f"Keterangan potongan maksimal {TEXT_MAX} karakter")
    return out


def _apply(t: Transaction, tx: TxInput, now: int) -> None:
    problems = validate(tx)
    if problems:
        raise ValueError("; ".join(problems))
    t.tx_type = tx.tx_type
    t.occurred_ts = tx.occurred_ts
    t.description = tx.description.strip()
    t.amount = tx.amount
    t.deduction = tx.deduction
    # catatan tanpa potongan tidak punya arti, jadi tidak disimpan
    t.deduction_note = ((tx.deduction_note or "").strip() or None) if tx.deduction else None
    t.category_id = tx.category_id
    t.updated_ts = now


def get(s: Session, tx_id: int) -> Transaction:
    t = s.get(Transaction, tx_id)
    if t is None:
        raise NotFound("Transaksi tidak ditemukan")
    return t


def create(s: Session, tx: TxInput, now: int, draft_id: int | None = None,
           source_hash: str | None = None) -> Transaction:
    t = Transaction(created_ts=now, draft_id=draft_id, source_hash=source_hash)
    _apply(t, tx, now)
    s.add(t)
    s.flush()
    return t


def create_many(s: Session, txs: Iterable[TxInput], now: int) -> None:
    """Untuk impor: dikirim sekaligus, bukan satu per satu."""
    rows = []
    for tx in txs:
        t = Transaction()
        _apply(t, tx, now)
        rows.append(dict(tx_type=t.tx_type, occurred_ts=t.occurred_ts, description=t.description, amount=t.amount,
                         deduction=t.deduction, deduction_note=t.deduction_note, category_id=t.category_id, created_ts=now, updated_ts=now))
    if rows:
        # render_nulls: tanpa ini baris dengan dan tanpa catatan dikirim terpisah-pisah
        s.execute(insert(Transaction).execution_options(render_nulls=True), rows)


def update(s: Session, tx_id: int, tx: TxInput, now: int) -> Transaction:
    t = get(s, tx_id)
    _apply(t, tx, now)
    s.flush()
    return t


def delete(s: Session, tx_id: int) -> None:
    s.delete(get(s, tx_id))
    s.flush()


def _between(s: Session, start: int, end: int) -> list[Transaction]:
    return list(s.scalars(select(Transaction)
                          .where(Transaction.occurred_ts >= start, Transaction.occurred_ts < end)
                          .order_by(Transaction.occurred_ts.desc(), Transaction.id.desc())))


def list_month(s: Session, year: int, month: int) -> list[Transaction]:
    """Transaksi satu bulan WIB, terbaru dulu."""
    return _between(s, *month_range(year, month))


def list_year(s: Session, year: int) -> list[Transaction]:
    """Transaksi satu tahun WIB, terlama dulu."""
    return _between(s, *year_range(year))[::-1]


def similar(s: Session, tx_type: str | None, ts: int, amount: int | None, source_hash: str | None = None) -> Transaction | None:
    """Transaksi yang mungkin sama: tipe dan nilainya sama di hari itu (WIB), atau dari gambar yang sama. Yang terakhir dicatat."""
    day = wib_ts(wib_datetime(ts).replace(hour=0, minute=0, second=0))
    same = (Transaction.amount == amount) & (Transaction.occurred_ts >= day) & (Transaction.occurred_ts < day + 86400)
    if tx_type is not None:
        same &= Transaction.tx_type == tx_type
    if source_hash:
        same = or_(same, Transaction.source_hash == source_hash)
    return s.scalar(select(Transaction).where(same).order_by(Transaction.id.desc()).limit(1))


_MONEY = re.compile(r"(?<!\S)(?:[-+−–]\s*)?(?:(?:rp\.?|idr)\s*)?([0-9][0-9.,]*)(?:\s*(rb|ribu|k|jt|juta))?(?!\S)", re.IGNORECASE)


def _has(word: str):
    """Kata di keterangan atau keterangan potongan, atau nominal yang sama persis (25000, 25.000, 25rb)."""
    found = [Transaction.description.icontains(word, autoescape=True), Transaction.deduction_note.icontains(word, autoescape=True)]
    try:
        n = parse_amount(word)
    except ValueError:
        pass
    else:
        net = Transaction.amount - Transaction.deduction, Transaction.amount + Transaction.deduction
        found += [Transaction.amount == n, (Transaction.deduction == n) & (Transaction.deduction > 0),
                  (Transaction.tx_type == "in") & (net[0] == n), (Transaction.tx_type == "out") & (net[1] == n)]
    return or_(*found)


def latest(s: Session, count: int = 5) -> list[Transaction]:
    """Yang terakhir dicatat, bukan yang tanggalnya terbaru: struk lama yang baru masuk tetap terlihat."""
    return list(s.scalars(select(Transaction).order_by(Transaction.created_ts.desc(), Transaction.id.desc()).limit(count)))


def search(s: Session, text: str) -> list[Transaction]:
    """Transaksi di semua bulan yang memuat semua kata di `text`, terbaru dulu. Nominal boleh ditulis terpisah
    seperti di halaman (Rp 25.000, 25 rb): dicari sebagai kata apa adanya dan sebagai satu nominal."""
    ways = {tuple(text.split()), tuple(_MONEY.sub(r"\1\2", text).split())}
    return list(s.scalars(select(Transaction).where(or_(*(and_(*map(_has, words)) for words in ways)))
                          .order_by(Transaction.occurred_ts.desc(), Transaction.id.desc())))


def totals(rows: Iterable[Transaction]) -> dict:
    """Masuk, keluar, dan sisa dari sekumpulan transaksi."""
    out = {"in": 0, "out": 0}
    for t in rows:
        out[t.tx_type] += total(t.tx_type, t.amount, t.deduction)
    return {**out, "net": out["in"] - out["out"]}


def current_month(s: Session, now: int) -> dict:
    """Bulan berjalan, dengan bulan lalu sampai tanggal yang sama sebagai pembanding."""
    today = wib_datetime(now)
    start, end = month_range(today.year, today.month)
    before, _ = month_range(today.year - (today.month == 1), (today.month - 2) % 12 + 1)
    rows = _between(s, start, end)
    return {"month": f"{today:%Y-%m}", "day": today.day, "days": (end - start) // 86400, **totals(rows), "count": len(rows),
            "prev": totals(_between(s, before, min(before + today.day * 86400, start)))}


def _by_category(s: Session, by_month: dict[int, list[Transaction]]) -> list[dict]:
    """Masuk dan keluar tiap bulan per kategori yang dipakai tahun itu; tanpa kategori paling akhir."""
    names = [*s.execute(select(Category.id, Category.name).order_by(Category.id)).all(), (None, NO_CATEGORY)]
    out = {i: {"id": i, "name": name, "in": [0] * 12, "out": [0] * 12} for i, name in names}
    used = set()
    for month, rows in by_month.items():
        for t in rows:
            key = t.category_id if t.category_id in out else None
            used.add(key)
            out[key][t.tx_type][month - 1] += total(t.tx_type, t.amount, t.deduction)
    return [c for i, c in out.items() if i in used]


def year_summary(s: Session, year: int, now: int) -> dict:
    """Total setahun, 12 bulan, daftar tahun yang punya data (ditambah tahun berjalan) terbaru dulu, dan total tiap tahun."""
    rows = _between(s, *year_range(year))
    by_month: dict[int, list[Transaction]] = {m: [] for m in range(1, 13)}
    for t in rows:
        by_month[wib_datetime(t.occurred_ts).month].append(t)
    by_year: dict[int, list] = {}
    for t in s.execute(select(Transaction.tx_type, Transaction.occurred_ts, Transaction.amount, Transaction.deduction)):
        by_year.setdefault(wib_datetime(t.occurred_ts).year, []).append(t)
    return {
        "year": year,
        "years": sorted(by_year.keys() | {wib_datetime(now).year}, reverse=True),
        "totals": totals(rows),
        "months": [{"month": m, **totals(by_month[m]), "count": len(by_month[m])} for m in by_month],
        "categories": _by_category(s, by_month),
        # tahun kosong di tengah tetap ada, supaya jarak di chart benar
        "yearly": [{"year": y, **totals(by_year.get(y, []))} for y in range(min(by_year), max(by_year) + 1)] if by_year else [],
    }

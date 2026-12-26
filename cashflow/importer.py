"""Impor CSV atau Excel dari spreadsheet lama, dan export CSV dengan kolom yang sama. Rencana dihitung dulu tanpa menulis apa pun; mengimpor file yang sama lagi
tidak menggandakan data."""
from __future__ import annotations

import csv
import io
import re
import warnings
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, time

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from sqlalchemy import select
from sqlalchemy.orm import Session

from cashflow import categories, ledger
from cashflow.bot.text_input import clean
from cashflow.ledger import TxInput
from cashflow.models import Transaction
from cashflow.money import format_rp, parse_amount
from cashflow.timeutil import fmt_wib, wib_ts

FIELDS = {"time": "Waktu", "type": "Tipe", "category": "Kategori", "description": "Keterangan", "amount": "Nilai", "deduction": "Potongan",
          "deduction_note": "Keterangan potongan"}
REQUIRED = ("time", "type", "description", "amount")
_TYPES = {"masuk": "in", "pemasukan": "in", "keluar": "out", "pengeluaran": "out"}
_TYPE_NAMES = {"in": "Pemasukan", "out": "Pengeluaran"}
_NAMES = {"time": ("waktu", "tanggal", "tgl", "date"), "type": ("tipe", "jenis", "type"),
          "category": ("kategori", "category"),
          "description": ("keterangan", "deskripsi", "description"), "amount": ("nilai", "nominal", "jumlah", "amount")}
# waktu pengisian Google Form: dipakai hanya bila tidak ada kolom waktu transaksi
_FORM_TIME = ({"timestamp"}, {"stempel", "waktu"}, {"cap", "waktu"})
_ORDERS = {"dmy": "hari/bulan", "mdy": "bulan/hari"}
_FRACTION = re.compile(r"[.,]([0-9]{1,2})(?:[.,]-)?(?:\s*rupiah)?$", re.IGNORECASE)
_TINY = 100
MAX_ROWS = 100_000
_MAX_UNZIPPED = 60 * 1024 * 1024   # file Excel adalah zip: yang kecil bisa mengembang sangat besar
_MAX_COLS = 60
_BATCH = 500
_LAST_ROW = 1_048_576   # batas Excel; nomor baris yang lebih besar hanya ada di file rusak
_HEADER_ROWS = 10   # judul kolom dicari di baris-baris pertama sheet
_CLOCK = r"(?:[T\s]+([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))?\s*([ap]m)?)?"
_DATE = re.compile(r"([0-9]{1,2})[/.-]([0-9]{1,2})[/.-]([0-9]{4}|[0-9]{2})" + _CLOCK, re.IGNORECASE)
_ISO = re.compile(r"([0-9]{4})[/-]([0-9]{1,2})[/-]([0-9]{1,2})" + _CLOCK, re.IGNORECASE)


@dataclass
class ImportPlan:
    ready: list[TxInput]
    bad: list[tuple[int, str]]   # nomor baris di spreadsheet, alasan
    existing: int                # baris yang sudah tercatat
    warnings: list[str] = field(default_factory=list)   # perlu dilihat pemilik sebelum mengimpor


class Problem(ValueError):
    """Pesannya ditujukan ke pemilik, berbeda dari ValueError milik openpyxl."""


@dataclass
class Table:
    headers: list[str]
    rows: list[tuple[int, list[str]]]   # nomor baris di spreadsheet, isi sel; baris kosong tidak ikut
    sheets: list[str] = field(default_factory=list)   # hanya Excel
    sheet: int = 0
    # hanya Excel, kuncinya (nomor baris, nomor kolom):
    not_money: dict[tuple[int, int], str] = field(default_factory=dict)   # angka yang tidak boleh dipakai sebagai nilai
    dates: set[tuple[int, int]] = field(default_factory=set)   # sel tanggal asli, bukan teks


def _no_progress(text: str, done: int | None = None, total: int | None = None) -> None:
    pass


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


def _limit(count: int) -> None:
    if count > MAX_ROWS:
        raise Problem(f"File berisi lebih dari {MAX_ROWS} baris. Pecah dulu menjadi beberapa file.")


def from_csv(text: str) -> Table:
    headers, rows = read(text)
    _limit(len(rows))
    return Table(headers, [(n, r) for n, r in enumerate(rows, 2) if any(c.strip() for c in r)])


def _cell_text(cell) -> str:
    """Isi sel sebagai teks yang tidak bisa salah baca: tanggal menjadi tahun-bulan-hari, angka tanpa pemisah."""
    v = cell.value
    if v is None:
        return ""
    if isinstance(v, datetime):
        if v.time() == time() and "h" not in (cell.number_format or "").lower():   # sel tanggal saja, tanpa jam
            return f"{v:%Y-%m-%d}"
        return f"{v:%Y-%m-%d %H:%M:%S}"
    if isinstance(v, date):
        return f"{v:%Y-%m-%d}"
    if isinstance(v, float):
        return str(round(v)) if _whole(v) else f"{v:.15g}"
    return str(v)


def _whole(v: float) -> bool:
    return abs(v - round(v)) < 1e-6   # selisih sekecil ini hanya sisa hitungan komputer


def _not_money(cell) -> str | None:
    """Di sheet berbahasa Inggris, 125.999 yang diketik sebagai ribuan tersimpan sebagai pecahan: tolak, jangan ditebak."""
    v = cell.value
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v == 0:
        return None
    if isinstance(v, float) and not _whole(v):
        return f'berisi pecahan: "{v:.15g}"'
    if re.search(r"\.0{3}", cell.number_format or ""):   # 125 tampil sebagai 125.000
        return f'tampil dengan 3 angka desimal, isi sebenarnya "{_cell_text(cell)}"'
    return None


_FORMULA = tuple("=+-@'")


_SPLIT_FORMULA = re.compile(r";(?=\s*[=+\-@])")


def plain(text: str | None) -> str:
    """Tanpa karakter nol (membuat file ditolak saat diimpor), dan tanpa titik koma di depan = + - @: Excel berbahasa
    Indonesia memisah kolom di titik koma, jadi sisanya akan menjadi rumus."""
    return _SPLIT_FORMULA.sub(",", clean((text or "").replace("\0", "")))


def _guard(text: str | None) -> str:
    """Teks yang diawali = + - @ dijalankan Excel sebagai rumus, padahal keterangan bisa berasal dari gambar struk.
    Tanda petik di depannya membuatnya tetap teks; _unguard membuangnya lagi saat impor."""
    text = plain(text)
    return "'" + text if text.startswith(_FORMULA) else text


def _unguard(text: str) -> str:
    return text[1:] if text.startswith("'") and text[1:].startswith(_FORMULA) else text


def to_csv(rows, names: dict[int, str]) -> str:
    """Kebalikan dari impor: kolomnya langsung dikenali, dan mengimpornya lagi tidak menggandakan data."""
    out = io.StringIO(newline="")
    w = csv.writer(out)
    w.writerow(FIELDS.values())
    for t in rows:
        w.writerow([fmt_wib(t.occurred_ts), _TYPE_NAMES[t.tx_type], _guard(names.get(t.category_id)), _guard(t.description), t.amount, t.deduction or "", _guard(t.deduction_note)])
    return "\ufeff" + out.getvalue()   # tanda UTF-8, supaya Excel tidak merusak hurufnya


def template(category: str) -> bytes:
    """File Excel contoh: semua judul kolom dan satu baris untuk ditiru."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Transaksi"
    ws.append(list(FIELDS.values()))
    ws.append([datetime(2026, 1, 31, 12), _TYPE_NAMES["out"], category, "Contoh, hapus baris ini", 25_000, 1_000, "Biaya admin"])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    ws["A2"].number_format = "yyyy-mm-dd hh:mm"
    ws["C2"].data_type = "s"   # nama yang diawali = bukan rumus
    for column, width in zip("ABCDEFG", (18, 14, 16, 34, 14, 14, 24)):
        ws.column_dimensions[column].width = width
    ws.freeze_panes = "A2"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _known(headers: list[str]) -> int:
    """Berapa kolom wajib yang dikenali."""
    found = guess_columns(headers)
    return sum(found[f] is not None for f in REQUIRED)


def _header_row(ws) -> tuple[int, list[str], bool] | None:
    """Nomor baris judul, isinya, dan apakah semua kolom wajib dikenali."""
    best, most = None, -1
    for n, row in enumerate(ws.iter_rows(max_row=_HEADER_ROWS, max_col=_MAX_COLS), 1):
        cells = [clean(_cell_text(c)) for c in row]
        while cells and not cells[-1]:
            cells.pop()
        if len(cells) < 2:
            continue
        known = _known(cells)
        if known > most:
            best, most = (n, cells, known == len(REQUIRED)), known
    return best


def from_excel(data: bytes, sheet: int | None = None, progress=_no_progress) -> Table:
    """`sheet` kosong: sheet pertama yang judul kolomnya dikenali. Dibaca dari memori, tidak ditulis ke disk."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > _MAX_UNZIPPED:
                raise Problem("Isi file Excel ini terlalu besar. Simpan sheet yang diperlukan saja, lalu coba lagi.")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")   # fitur Excel yang tidak dipakai di sini
            return _read_excel(data, sheet, progress)
    except Problem:
        raise
    except Exception:   # openpyxl melempar bermacam-macam error untuk file rusak
        raise ValueError(_BROKEN) from None


_BROKEN = "File Excel ini tidak bisa dibaca. Simpan ulang sebagai .xlsx atau CSV, lalu coba lagi."
_NO_HEADER = "Tidak ada sheet dengan judul kolom, misalnya Timestamp, Jumlah, Tipe, Keterangan"


def _read_excel(data: bytes, sheet: int | None, progress) -> Table:
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        sheets = wb.worksheets
        if sheet is not None and not 0 <= sheet < len(sheets):
            raise Problem("Pilihan sheet tidak sesuai dengan file ini")
        heads, sizes = {}, {}
        for i, ws in enumerate(sheets):
            if sheet in (None, i):
                sizes[i] = ws.max_row
                ws.reset_dimensions()   # ukuran yang tertulis di file bisa salah
                heads[i] = _header_row(ws)
        found = [i for i, h in heads.items() if h]
        if not found:
            raise Problem(_NO_HEADER)
        at = next((i for i in found if heads[i][2]), found[0])
        start, headers, _ = heads[at]
        total = sizes[at] if sizes[at] and sizes[at] > start else None
        t = Table(headers, [], [ws.title for ws in sheets], at)
        for n, row in enumerate(sheets[at].iter_rows(max_col=len(headers)), 1):   # kolom di luar judul tidak dibaca
            if n % 200 == 0:
                progress("Membaca file", min(n, total) if total else None, total)
            if n > _LAST_ROW:
                raise Problem(_BROKEN)
            if n <= start:
                continue
            cells = [_cell_text(c) for c in row]
            if any(c.strip() for c in cells):
                t.rows.append((n, cells))
                _limit(len(t.rows))
                for i, c in enumerate(row):
                    if isinstance(c.value, date):
                        t.dates.add((n, i))
                    elif why := _not_money(c):
                        t.not_money[n, i] = why
        return t
    finally:
        wb.close()


def open_file(data: bytes, sheet: int | None = None, progress=_no_progress) -> Table:
    """CSV atau Excel, dikenali dari isinya, bukan dari nama filenya."""
    if data.startswith(b"PK\x03\x04"):
        return from_excel(data, sheet, progress)
    if data.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValueError("File Excel lama (.xls) atau yang memakai password belum bisa dibaca. Simpan ulang sebagai .xlsx.")
    if b"\0" in data[:4096]:
        raise ValueError("File ini bukan CSV atau Excel (.xlsx)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError('File ini bukan UTF-8, jadi hurufnya bisa rusak. Simpan ulang sebagai "CSV UTF-8" '
                         "atau .xlsx, lalu pilih lagi.") from None
    return from_csv(text)


def guess_columns(headers: list[str]) -> dict:
    """Isian -> nomor kolom, atau None bila tidak ditemukan."""
    words = [re.findall(r"[a-z]+", h.lower()) for h in headers]
    out = dict.fromkeys(FIELDS)
    for i, w in enumerate(words):
        if {"potongan", "admin"} & set(w):
            name = "deduction_note" if {"keterangan", "ket", "catatan"} & set(w) else "deduction"
            if out[name] is None:
                out[name] = i
    used = {i for i in out.values() if i is not None}
    form = [i for i, w in enumerate(words) if any(f <= set(w) for f in _FORM_TIME)]
    for name, names in _NAMES.items():
        exact = [i for n in names for i, w in enumerate(words) if w == [n]]
        partial = [i for n in names for i, w in enumerate(words) if n in w]
        found = [i for i in exact + partial if i not in form] + (form if name == "time" else [])
        out[name] = next((i for i in found if i not in used), None)
        used.add(out[name])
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


def _amount(text: str) -> int:
    """Pecahan ditolak, bukan dibulatkan: di sheet berbahasa Inggris 12.500 bisa terekspor sebagai 12.5."""
    value, m = parse_amount(text), _FRACTION.search(text)
    if m and int(m[1]):
        raise ValueError(f'berisi pecahan: "{text[:30]}"')
    return value


def _order_warning(dates: list[tuple[int, str]], order: str) -> str | None:
    """Tanda bahwa urutan tanggal yang dipilih salah atau hanya dugaan."""
    wrong, unsure, sure = [], False, False
    for number, text in dates:
        m = _DATE.fullmatch(text)
        if not m:
            continue
        a, b = int(m[1]), int(m[2])
        day, month = (a, b) if order == "dmy" else (b, a)
        if month > 12 >= day:
            wrong.append(number)
        sure |= day > 12 >= month
        unsure |= a != b and max(a, b) <= 12
    other = _ORDERS["mdy" if order == "dmy" else "dmy"]
    if wrong:
        return (f"{len(wrong)} tanggal hanya masuk akal bila dibaca {other}, misalnya baris {wrong[0]}. "
                "Tanggal lain di file ini mungkin ikut terbalik; periksa sebelum mengimpor.")
    if unsure and not sure:
        return f"Urutan tanggal tidak bisa dipastikan dari isi file. Periksa contoh di bawah: dibaca {_ORDERS[order]}."
    return None


def _mixed_warning(t: Table, column: int, dates: list[tuple[int, str]]) -> str | None:
    """05/01 yang diketik di sheet berbahasa Inggris menjadi tanggal 1 Mei, sedangkan 13/01 tetap teks."""
    real = next((n for n, _ in dates if (n, column) in t.dates), None)
    text = next((n for n, value in dates if (n, column) not in t.dates and _DATE.fullmatch(value)), None)
    if real is None or text is None:
        return None
    return (f"Kolom waktu mencampur tanggal asli (misalnya baris {real}) dan tanggal berupa teks (misalnya baris {text}). "
            "Hari dan bulan di tanggal asli bisa sudah tertukar di spreadsheet; periksa sebelum mengimpor.")


def _same(name: str) -> str:
    """Bentuk nama kategori untuk dibandingkan: huruf besar kecil dan tanda dari export tidak membedakan."""
    return _unguard(plain(name)).casefold()


def _row(cell, order: str, known: dict[str, int]) -> tuple[TxInput | None, str]:
    """Satu baris menjadi transaksi, atau None beserta semua alasannya."""
    problems, tx = [], TxInput("", 0, _unguard(cell("description")), 0, 0, _unguard(cell("deduction_note")) or None)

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

    def kategori(text: str) -> int:
        if _same(text) not in known:
            raise ValueError(f'Kategori tidak dikenali: "{text[:40]}". Tambahkan dulu di Setting.')
        return known[_same(text)]

    tx.occurred_ts = attempt("time", lambda t: _time(t, order))
    tx.tx_type = attempt("type", tipe)
    tx.category_id = attempt("category", kategori, required=False) or None
    attempt("description", str)
    tx.amount = attempt("amount", _amount)
    tx.deduction = attempt("deduction", lambda t: 0 if t == "-" else _amount(t), required=False)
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


def _key(t) -> tuple:
    """Tanda transaksi yang sama. Potongan tidak ikut: bisa baru dicocokkan atau diubah belakangan."""
    return (t.tx_type, t.occurred_ts, _unguard(plain(t.description)), t.amount)


def plan(s: Session, t: Table, columns: dict, date_order: str, progress=_no_progress) -> ImportPlan:
    if date_order not in ("dmy", "mdy"):
        raise ValueError("Pilih urutan tanggal: hari/bulan atau bulan/hari")
    _check_columns(t.headers, columns)
    good, bad, dates, tiny = [], [], [], []
    names = {_same(name): i for i, name in categories.names(s).items()}
    for i, (number, row) in enumerate(t.rows, 1):
        if i % 200 == 0 or i == len(t.rows):
            progress("Memeriksa baris", i, len(t.rows))

        def cell(field: str) -> str:
            i = columns.get(field)
            return clean(row[i]) if i is not None and i < len(row) else ""
        dates.append((number, cell("time")))
        if any(c.strip() for c in row[len(t.headers):]):   # "25,000" tanpa tanda kutip terbelah menjadi dua kolom
            bad.append((number, "Jumlah kolom lebih banyak daripada judulnya"))
            continue
        wrong = [f"{FIELDS[f]}: {t.not_money[number, columns[f]]}" for f in ("amount", "deduction")
                 if (number, columns.get(f)) in t.not_money]
        if wrong:
            bad.append((number, "; ".join(wrong)))
            continue
        tx, why = _row(cell, date_order, names)
        if tx is None:
            bad.append((number, why))
        else:
            good.append(tx)
            if tx.amount < _TINY:
                tiny.append((number, tx.amount))
    # dihitung per jumlah: dua kopi yang persis sama di file tetap dua transaksi
    known: Counter = Counter()
    if good:
        times = [t.occurred_ts for t in good]
        known.update(map(_key, s.execute(select(
            Transaction.tx_type, Transaction.occurred_ts, Transaction.description, Transaction.amount).where(
            Transaction.occurred_ts >= min(times), Transaction.occurred_ts <= max(times)))))
    ready = []
    for tx in good:
        if known[_key(tx)] > 0:
            known[_key(tx)] -= 1
        else:
            ready.append(tx)
    warnings = [w for w in [_order_warning(dates, date_order), _mixed_warning(t, columns["time"], dates)] if w]
    if tiny:
        warnings.append(f"{len(tiny)} baris bernilai di bawah {format_rp(_TINY)}, misalnya baris {tiny[0][0]}: "
                        f"{format_rp(tiny[0][1])}. Periksa format angka di spreadsheet.")
    empty = sum(t.category_id is None for t in ready)
    if empty and columns.get("category") is not None:
        warnings.append(f"{empty} baris tanpa kategori. Tetap bisa diimpor; kategorinya bisa diisi nanti di halaman Transaksi.")
    return ImportPlan(ready, bad, len(good) - len(ready), warnings)


def commit(s: Session, p: ImportPlan, now: int, progress=_no_progress) -> int:
    """Semua baris siap masuk sekaligus, atau tidak ada yang masuk."""
    try:
        for i in range(0, len(p.ready), _BATCH):
            ledger.create_many(s, p.ready[i:i + _BATCH], now)
            progress("Menyimpan transaksi", min(i + _BATCH, len(p.ready)), len(p.ready))
        s.commit()
    except Exception:
        s.rollback()
        raise
    return len(p.ready)

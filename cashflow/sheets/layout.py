"""Isi file backup di Google Sheets: membandingkannya dengan database, lalu menyusun permintaan tulisnya.
Tanpa jaringan dan database. Isi lama yang diedit atau dihapus tidak pernah dibuang, hanya dipindah ke tabnya sendiri."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field

from cashflow.importer import FIELDS, plain
from cashflow.money import total
from cashflow.timeutil import fmt_wib, wib_datetime

ALL, EDITED, DELETED = "Semua transaksi", "Diedit", "Dihapus"
LIMIT = 10   # lebih banyak dari ini yang hilang sekaligus: tanya pemilik dulu
_TYPES = {"in": "Pemasukan", "out": "Pengeluaran"}
_HEAD = (*FIELDS.values(), "ID", "Dicatat")
_MONTH_HEAD = (*FIELDS.values(), "Total")
_HEADS = {ALL: _HEAD, EDITED: (*_HEAD, "Diedit pada"), DELETED: (*_HEAD, "Dihapus pada")}
_MONTH = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")
_YEAR = re.compile(r"([0-9]{4})-")
_MONTH_HEADER_ROW = 5
_MIN_ROWS = 100

Cells = tuple   # 9 nilai sesuai kolom Semua transaksi
_TYPE, _CATEGORY, _ID = _HEAD.index("Tipe"), _HEAD.index("Kategori"), _HEAD.index("ID")   # sebelum ID: isi transaksi


@dataclass(frozen=True)
class Row:
    year: int
    month: int
    cells: Cells
    total: int
    updated: str
    category_id: int | None = None


@dataclass(frozen=True)
class Tab:
    sheet_id: int
    title: str
    index: int
    rows: int
    header: tuple[str, ...]   # () bila tabnya kosong


@dataclass
class Book:
    tabs: list[Tab]
    old: list[Cells]   # baris Semua transaksi, tanpa judul dan baris kosong


@dataclass
class Diff:
    edited: list[tuple[Cells, str]] = field(default_factory=list)   # isi lama, waktu diedit
    deleted: list[Cells] = field(default_factory=list)
    moved_out: bool = False


class LayoutProblem(ValueError):
    """Pesannya ditujukan ke pemilik."""


# ---- baris ---------------------------------------------------------------------
def to_rows(transactions, names: dict[int, str]) -> list[Row]:
    """Terlama dulu. `names`: nama tiap kategori."""
    out = []
    for t in sorted(transactions, key=lambda t: (t.occurred_ts, t.id)):
        at = wib_datetime(t.occurred_ts)
        cells = (fmt_wib(t.occurred_ts), _TYPES[t.tx_type], plain(names.get(t.category_id)), plain(t.description), t.amount,
                 t.deduction or "", plain(t.deduction_note), t.id, fmt_wib(t.created_ts))
        out.append(Row(at.year, at.month, cells, total(t.tx_type, t.amount, t.deduction), fmt_wib(t.updated_ts),
                       t.category_id))
    return out


def fingerprint(rows: list[Row]) -> str:
    return hashlib.sha256(json.dumps([r.cells for r in rows]).encode()).hexdigest()


def _tidy(raw) -> Cells:
    """Google tidak mengirim sel kosong di ujung baris, dan bisa mengirim 75000 sebagai 75000.0."""
    cells = [int(v) if isinstance(v, float) and v.is_integer() else "" if v is None else v for v in raw[:len(_HEAD)]]
    return (*cells, *[""] * (len(_HEAD) - len(cells)))


# ---- memeriksa dan membandingkan -------------------------------------------------
def header_row(title: str) -> int:
    return _MONTH_HEADER_ROW if _MONTH.fullmatch(title) else 1


def expected_header(title: str) -> tuple[str, ...] | None:
    """None: bukan tab milik app."""
    return _HEADS.get(title) or (_MONTH_HEAD if _MONTH.fullmatch(title) else None)


def _before_categories(head: tuple[str, ...], found: tuple[str, ...]) -> bool:
    old = tuple(h for h in head if h != "Kategori")
    return found[:len(old)] == old


def check(year: int, book: Book) -> None:
    for tab in book.tabs:
        head = expected_header(tab.title)
        if _MONTH.fullmatch(tab.title) and not tab.title.startswith(f"{year}-"):
            continue   # tidak pernah ditulis app di file ini
        if head and _before_categories(head, tab.header):
            raise LayoutProblem("Spreadsheet ini dibuat sebelum ada kategori. Buat spreadsheet baru yang kosong, bagikan, "
                                "lalu ganti link-nya di Setting.")
        if head and tab.header and tab.header != head:
            raise LayoutProblem(f'Tab "{tab.title}" sudah ada dan isinya bukan dari app ini. Ganti nama tab itu, atau '
                                "pakai spreadsheet baru yang kosong.")
    for cells in map(_tidy, book.old):
        found = _YEAR.match(str(cells[0]))
        if found and int(found[1]) != year:
            raise LayoutProblem(f"File untuk {year} berisi transaksi tahun {found[1]}. Link-nya mungkin tertukar; "
                                "periksa link tiap tahun.")


def _key(cells: Cells) -> tuple:
    return _without_category(cells)[:4]   # waktu, tipe, keterangan, nilai: sama dengan tanda transaksi yang sama saat impor


def _without_category(cells: Cells) -> Cells:
    return cells[:_CATEGORY] + cells[_CATEGORY + 1:]


def _same_content(old: Cells, new: Row, names: set[str], before: dict[str, str]) -> bool:
    """Kategori yang baru diisi, atau yang namanya diganti di Setting, bukan perubahan pada transaksinya. Nama lama bisa
    sudah dipakai kategori lain, jadi dicocokkan juga dengan nama saat sinkron terakhir."""
    if old[:_ID] == new.cells[:_ID]:
        return True
    moved = old[_CATEGORY] in names and before.get(str(new.category_id)) != old[_CATEGORY]
    return not moved and _without_category(old[:_ID]) == _without_category(new.cells[:_ID])


def compare(year: int, old: list[Cells], db: list[Row], names: set[str],
            before: dict[str, str]) -> Diff:
    """`db` berisi semua tahun, supaya transaksi yang pindah tahun tidak dikira dihapus. `names`: nama semua kategori
    sekarang; `before`: nomor dan namanya saat sinkron terakhir. Keduanya dirapikan dengan plain."""
    old = [_tidy(c) for c in old]
    known = {r.cells[_ID:]: r for r in db}   # ID saja tidak cukup: database baru memakai ulang nomor yang sama
    used = {c[_ID:] for c in old}
    # transaksi yang dipulihkan lewat impor punya ID baru; dihitung per jumlah supaya kembarannya tetap dibedakan
    fresh = [r for r in db if r.cells[_ID:] not in used]
    exact = Counter(r.cells[:_ID] for r in fresh)
    lost = []
    diff = Diff()
    for cells in old:
        now = known.get(cells[_ID:])
        if now is not None:
            if not _same_content(cells, now, names, before):
                diff.edited.append((cells, now.updated))
                diff.moved_out |= now.year != year
        elif exact[cells[:_ID]] > 0:
            exact[cells[:_ID]] -= 1
        else:
            lost.append(cells)
    # sisanya: dicatat ulang dengan potongan atau kategori yang berbeda, atau memang dihapus
    similar: dict[tuple, list[Row]] = {}
    for r in reversed(fresh):
        if exact[r.cells[:_ID]] > 0:
            exact[r.cells[:_ID]] -= 1
            similar.setdefault(_key(r.cells), []).append(r)
    for cells in lost:
        if again := similar.get(_key(cells)):
            at = next((i for i, r in enumerate(again) if _same_content(cells, r, names, before)), None)
            now = again.pop() if at is None else again.pop(at)
            if at is None:
                diff.edited.append((cells, now.updated))
        else:
            diff.deleted.append(cells)
    return diff


def stale_months(year: int, old: list[Cells], db: list[Row]) -> set[int]:
    """Bulan yang isinya di Sheets berbeda dari database. Semua transaksi dan tab bulan selalu ditulis bersama, jadi
    yang pertama cukup untuk mengetahui keadaan tab bulannya."""
    def group(rows):
        out: dict[str, Counter] = {}
        for cells in rows:
            out.setdefault(str(cells[0])[:7], Counter())[cells] += 1
        return out
    there, here = group(map(_tidy, old)), group(r.cells for r in db if r.year == year)
    return {m for m in range(1, 13) if there.get(f"{year}-{m:02d}") != here.get(f"{year}-{m:02d}")}


def needs_approval(diff: Diff, old: list[Cells], db: list[Row]) -> bool:
    return len(diff.deleted) > LIMIT or bool(old and not db)


# ---- menyusun permintaan ---------------------------------------------------------
def _cell(value) -> dict:
    if value == "":
        return {}
    kind = "numberValue" if isinstance(value, (int, float)) and not isinstance(value, bool) else "stringValue"
    return {"userEnteredValue": {kind: value if kind == "numberValue" else str(value)}}


def _data(rows) -> list[dict]:
    return [{"values": [_cell(v) for v in row]} for row in rows]


class _Writer:
    def __init__(self, tabs: list[Tab]):
        self.out: list[dict] = []
        self.tabs = {t.title: t for t in tabs}
        self.order = [t.title for t in sorted(tabs, key=lambda t: t.index)]
        self._ids = {t.sheet_id for t in tabs}

    def _add(self, title: str, index: int, rows: int) -> None:
        sheet_id = next(n for n in range(1, len(self._ids) + 2) if n not in self._ids)
        self._ids.add(sheet_id)
        self.order.insert(index, title)
        self.tabs[title] = Tab(sheet_id, title, index, rows, ())
        self.out.append({"addSheet": {"properties": {
            "sheetId": sheet_id, "title": title, "index": index,
            "gridProperties": {"rowCount": rows, "columnCount": 12, "frozenRowCount": header_row(title)}}}})
        self.out.append({"addProtectedRange": {"protectedRange": {"range": {"sheetId": sheet_id}, "warningOnly": True}}})
        # Diedit dan Dihapus tanpa format: baris baru ditambahkan setelah baris berisi, dan sel berformat bisa ikut dihitung
        money = {ALL: [(4, 6)], EDITED: [], DELETED: []}.get(title, [(1, 2), (4, 6), (7, 8)])
        for start, end in money:
            self.out.append({"repeatCell": {
                "range": {"sheetId": sheet_id, "startColumnIndex": start, "endColumnIndex": end},
                "cell": {"userEnteredFormat": {"numberFormat": {"type": "NUMBER", "pattern": "#,##0"}}},
                "fields": "userEnteredFormat.numberFormat"}})
        for column, width in ((0, 150), (3, 240)):
            self.out.append({"updateDimensionProperties": {
                "range": {"sheetId": sheet_id, "dimension": "COLUMNS", "startIndex": column, "endIndex": column + 1},
                "properties": {"pixelSize": width}, "fields": "pixelSize"}})

    def _properties(self, title: str, values: dict, fields: str) -> None:
        self.out.append({"updateSheetProperties": {"properties": {"sheetId": self.tabs[title].sheet_id, **values},
                                                   "fields": fields}})

    def replace(self, title: str, index: int, rows: list) -> None:
        """Seluruh isi kolom app diganti; sisa baris lama ikut kosong. Kolom di kanannya tidak disentuh."""
        if title not in self.tabs:
            self._add(title, index, max(len(rows), _MIN_ROWS))
        elif self.tabs[title].rows < len(rows):
            self._properties(title, {"gridProperties": {"rowCount": len(rows)}}, "gridProperties.rowCount")
        self.out.append({"updateCells": {
            "range": {"sheetId": self.tabs[title].sheet_id, "startRowIndex": 0, "startColumnIndex": 0,
                      "endColumnIndex": len(expected_header(title))},
            "rows": _data(rows), "fields": "userEnteredValue"}})

    def first(self, title: str) -> None:
        if self.order[0] != title:
            self._properties(title, {"index": 0}, "index")
            self.order.remove(title)
            self.order.insert(0, title)

    def append(self, title: str, rows: list) -> None:
        if title not in self.tabs:
            self._add(title, len(self.order), _MIN_ROWS)
        if not self.tabs[title].header:
            head = expected_header(title)
            self.out.append({"updateCells": {
                "range": {"sheetId": self.tabs[title].sheet_id, "startRowIndex": 0, "endRowIndex": 1, "startColumnIndex": 0,
                          "endColumnIndex": len(head)},
                "rows": _data([head]), "fields": "userEnteredValue"}})
        if rows:
            self.out.append({"appendCells": {"sheetId": self.tabs[title].sheet_id, "rows": _data(rows),
                                             "fields": "userEnteredValue"}})

    def month_index(self, title: str) -> int:
        """Bulan terbaru di kiri."""
        months = [t for t in self.order if _MONTH.fullmatch(t)]
        older = next((t for t in months if t < title), None)
        if older:
            return self.order.index(older)
        return self.order.index(months[-1]) + 1 if months else 1


def _month_sheet(rows: list[Row]) -> list:
    money = {name: sum(r.total for r in rows if r.cells[_TYPE] == name) for name in _TYPES.values()}
    came, went = money[_TYPES["in"]], money[_TYPES["out"]]
    return [("Masuk", came), ("Keluar", went), ("Sisa", came - went), (), _MONTH_HEAD,
            *((*r.cells[:_ID], r.total) for r in rows)]


def requests(year: int, book: Book, db: list[Row], diff: Diff, now: str, months: set[int] | None) -> list[dict]:
    """Isi satu batchUpdate, yang berhasil semua atau gagal semua. months None: semua bulan ditulis."""
    mine = [r for r in db if r.year == year]
    w = _Writer(book.tabs)
    w.replace(ALL, 0, [_HEAD, *(r.cells for r in mine)])
    w.first(ALL)
    by_month: dict[int, list[Row]] = {}
    for r in mine:
        by_month.setdefault(r.month, []).append(r)
    for month in range(12, 0, -1):
        title, rows = f"{year}-{month:02d}", by_month.get(month, [])
        if title in w.tabs:
            wanted = months is None or month in months
        else:
            wanted = bool(rows)
        if wanted:
            w.replace(title, w.month_index(title), _month_sheet(rows))
    w.append(EDITED, [(*cells, at) for cells, at in diff.edited])
    w.append(DELETED, [(*cells, now) for cells in diff.deleted])
    return w.out

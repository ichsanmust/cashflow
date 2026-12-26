"""REST API transaksi dan resume. Body diperiksa sendiri (bukan lewat model di parameter) supaya
pesan 422 berupa satu kalimat Indonesia yang bisa langsung ditampilkan di form."""
from __future__ import annotations

import re
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, StrictInt, StrictStr, ValidationError

from cashflow import categories, importer, ledger
from cashflow.ai import usage
from cashflow.money import MAX_AMOUNT, total
from cashflow.timeutil import wib_datetime, wib_ts
from cashflow.web.api import _now, authed, mutating

router = APIRouter(prefix="/api")

_YEAR = re.compile(r"20[0-9]{2}")
_MONTH = re.compile(r"(20[0-9]{2})-(0[1-9]|1[0-2])")
_WHEN = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")
_HASH = re.compile(r"[0-9a-f]{64}")
_QUERY_MAX, _WORDS_MAX = 100, 10
_INT_MAX = 2**31 - 1   # batas kolom INT; lebih dari ini database error
_WHEN_FORMAT = "%Y-%m-%dT%H:%M"

_PROBLEMS = {
    "type": "Tipe harus pemasukan atau pengeluaran",
    "occurred_at": "Waktu wajib diisi, contoh 2026-12-25T13:20",
    "description": "Keterangan wajib diisi",
    "amount": "Nilai harus bilangan bulat",
    "deduction": "Potongan harus bilangan bulat",
    "deduction_note": "Keterangan potongan harus berupa teks",
    "source_hash": "Tanda file tidak dikenal",
    "category_id": "Kategori tidak dikenal",
}


class TxBody(BaseModel):
    type: StrictStr
    occurred_at: StrictStr
    description: StrictStr
    amount: StrictInt
    deduction: StrictInt = 0
    deduction_note: StrictStr | None = None
    source_hash: StrictStr | None = None   # dari /api/receipt, untuk mengenali struk yang sama
    category_id: StrictInt | None = None


async def _read(request: Request, model: type[BaseModel]):
    try:
        raw = await request.json()
    except ValueError:
        raw = None
    if not isinstance(raw, dict):
        raise HTTPException(422, "Isi permintaan harus objek JSON")
    try:
        return model.model_validate(raw)
    except ValidationError as e:
        fields = dict.fromkeys(err["loc"][0] for err in e.errors())
        raise HTTPException(422, "; ".join(_PROBLEMS[f] for f in fields)) from None


async def _read_tx(request: Request) -> tuple[ledger.TxInput, str | None]:
    body = await _read(request, TxBody)
    try:
        if not _WHEN.fullmatch(body.occurred_at):
            raise ValueError
        ts = wib_ts(datetime.strptime(body.occurred_at, _WHEN_FORMAT))
    except ValueError:
        raise HTTPException(422, _PROBLEMS["occurred_at"]) from None
    if body.source_hash is not None and not _HASH.fullmatch(body.source_hash):
        raise HTTPException(422, _PROBLEMS["source_hash"])
    if body.category_id is not None and abs(body.category_id) > _INT_MAX:
        raise HTTPException(422, _PROBLEMS["category_id"])
    return (ledger.TxInput(body.type, ts, body.description, body.amount, body.deduction, body.deduction_note,
                           body.category_id), body.source_hash)


def _check_category(s, category_id: int | None) -> None:
    """Untuk kategori yang baru dipilih: wajib diisi dan masih aktif."""
    if category_id is None:
        raise HTTPException(422, "Kategori wajib dipilih")
    if not categories.usable(s, category_id):
        raise HTTPException(422, "Kategori ini sudah tidak aktif. Pilih yang lain.")


def _item(t, names: dict[int, str]) -> dict:
    return {"id": t.id, "type": t.tx_type, "occurred_at": wib_datetime(t.occurred_ts).strftime(_WHEN_FORMAT),
            "description": t.description, "amount": t.amount, "deduction": t.deduction,
            "deduction_note": t.deduction_note, "total": total(t.tx_type, t.amount, t.deduction),
            "category_id": t.category_id, "category": names.get(t.category_id)}


def _items(s, rows) -> list[dict]:
    reads = usage.by_file(s, {t.source_hash for t in rows if t.source_hash})   # ai null: diisi tangan
    names = categories.names(s)
    return [{**_item(t, names), "ai": reads.get(t.source_hash)} for t in rows]


def _id(tx_id: str) -> int:
    # id yang mustahil (bukan angka, atau melebihi BIGINT) sama saja dengan tidak ada
    if not re.fullmatch(r"[0-9]{1,18}", tx_id):
        raise HTTPException(404, "Transaksi tidak ditemukan")
    return int(tx_id)


def _year(year: str | None = None) -> int:
    if year is None:
        return wib_datetime(_now()).year
    if not _YEAR.fullmatch(year):
        raise HTTPException(422, f"Tahun harus antara {ledger.MIN_YEAR} dan {ledger.MAX_YEAR}")
    return int(year)


@router.get("/summary", dependencies=authed)
def get_summary(request: Request, year: int = Depends(_year)):
    with request.app.state.session_factory() as s:
        names = categories.names(s)
        return {**ledger.year_summary(s, year, _now()), "current": ledger.current_month(s, _now()), "ai": usage.year(s, year),
                "latest": [_item(t, names) for t in ledger.latest(s)]}


@router.get("/export", dependencies=authed)
def get_export(request: Request, year: int = Depends(_year)):
    """Transaksi setahun sebagai CSV yang bisa diimpor lagi. Dibuat di memori, tidak ditulis ke disk."""
    with request.app.state.session_factory() as s:
        text = importer.to_csv(ledger.list_year(s, year), categories.names(s))
    return Response(text, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="cashflow-{year}.csv"', "Cache-Control": "no-store"})


@router.get("/transactions", dependencies=authed)
def get_transactions(request: Request, month: str | None = None):
    if month is None:
        month = wib_datetime(_now()).strftime("%Y-%m")
    m = _MONTH.fullmatch(month)
    if not m:
        raise HTTPException(422, "Bulan harus berbentuk YYYY-MM, contoh 2026-12")
    with request.app.state.session_factory() as s:
        rows = ledger.list_month(s, int(m[1]), int(m[2]))
        return {"month": month, "totals": ledger.totals(rows), "items": _items(s, rows)}


@router.post("/search", dependencies=mutating)
def post_search(request: Request, q: StrictStr = Body(embed=True)):
    """POST walau hanya membaca: kata kuncinya tidak ikut tercatat di log server."""
    words = q.split()
    if not words or len(q) > _QUERY_MAX or len(words) > _WORDS_MAX:
        raise HTTPException(422, f"Kata kunci harus diisi, maksimal {_WORDS_MAX} kata dan {_QUERY_MAX} huruf")
    if any("\ud800" <= c <= "\udfff" for c in q):   # potongan emoji, tidak bisa dikirim ke database
        raise HTTPException(422, "Kata kunci berisi karakter yang tidak dikenali")
    with request.app.state.session_factory() as s:
        rows = ledger.search(s, q)
        return {"totals": ledger.totals(rows), "items": _items(s, rows)}


class SimilarBody(BaseModel):
    type: Literal["in", "out"]
    occurred_at: StrictStr = Field(pattern=r"^20[0-9]{2}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}$")
    amount: StrictInt = Field(ge=1, le=MAX_AMOUNT)
    source_hash: StrictStr | None = Field(None, pattern=f"^{_HASH.pattern}$")


async def _read_similar(request: Request) -> SimilarBody:
    return await _read(request, SimilarBody)


@router.post("/similar", dependencies=mutating)
def post_similar(request: Request, body: SimilarBody = Depends(_read_similar)):
    """Untuk form: transaksi yang mungkin sama dengan yang sedang diisi. Tidak menghalangi simpan."""
    try:
        ts = wib_ts(datetime.strptime(body.occurred_at, _WHEN_FORMAT))
    except ValueError:
        raise HTTPException(422, _PROBLEMS["occurred_at"]) from None
    with request.app.state.session_factory() as s:
        t = ledger.similar(s, body.type, ts, body.amount, body.source_hash)
        return {"match": t and _item(t, categories.names(s))}


@router.post("/transactions", status_code=201, dependencies=mutating)
def post_transaction(request: Request, body: tuple = Depends(_read_tx)):
    tx, source_hash = body
    with request.app.state.session_factory() as s:
        _check_category(s, tx.category_id)
        try:
            t = ledger.create(s, tx, _now(), source_hash=source_hash)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        item = _item(t, categories.names(s))
        s.commit()
    return item


@router.put("/transactions/{tx_id}", dependencies=mutating)
def put_transaction(tx_id: str, request: Request, body: tuple = Depends(_read_tx)):
    key = _id(tx_id)
    tx, _ = body
    with request.app.state.session_factory() as s:
        try:
            old = ledger.get(s, key)
            # Yang tidak diubah boleh tetap: kosong pada transaksi lama, atau kategori yang sudah nonaktif.
            if tx.category_id != old.category_id:
                _check_category(s, tx.category_id)
            old_ts = old.occurred_ts
            # Form hanya punya menit: detik aslinya dipertahankan selama menitnya tidak diubah.
            if old_ts - old_ts % 60 == tx.occurred_ts:
                tx.occurred_ts = old_ts
            item = _item(ledger.update(s, key, tx, _now()), categories.names(s))
        except ledger.NotFound as e:
            raise HTTPException(404, str(e)) from None
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        s.commit()
    return item


@router.delete("/transactions/{tx_id}", dependencies=mutating)
def delete_transaction(tx_id: str, request: Request):
    key = _id(tx_id)
    with request.app.state.session_factory() as s:
        try:
            ledger.delete(s, key)
        except ledger.NotFound as e:
            raise HTTPException(404, str(e)) from None
        s.commit()
    return {"ok": True}

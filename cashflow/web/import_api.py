"""REST impor CSV data lama: pratinjau lalu simpan."""
from __future__ import annotations

import json
import threading

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StrictInt, StrictStr, ValidationError

from cashflow import importer, ledger
from cashflow.money import total
from cashflow.timeutil import wib_datetime
from cashflow.web.api import _now, mutating

MAX_BODY = 4 * 1024 * 1024
BAD_SHOWN = 100
SAMPLE = 5
# Satu per satu: dua klik Impor tidak boleh sama-sama menganggap datanya baru, dan file besar memakan memori.
_LOCK = threading.Lock()

router = APIRouter(prefix="/api/import", dependencies=mutating)


class ImportBody(BaseModel):
    csv: StrictStr
    columns: dict[StrictStr, StrictInt | None] | None = None
    date_order: StrictStr | None = None


async def _body(request: Request) -> ImportBody:
    """Dibaca sendiri supaya file yang terlalu besar ditolak sebelum memenuhi memori."""
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY:
            raise HTTPException(413, "File terlalu besar, maksimal 4 MB")
    try:
        body = ImportBody.model_validate(json.loads(raw))
        body.csv.encode()   # karakter rusak ditolak di sini, bukan oleh database
        return body
    except (ValidationError, ValueError, RecursionError):
        raise HTTPException(422, "Permintaan impor tidak lengkap") from None


def _item(t: ledger.TxInput) -> dict:
    return {"type": t.tx_type, "occurred_at": f"{wib_datetime(t.occurred_ts):%Y-%m-%dT%H:%M}", "description": t.description,
            "amount": t.amount, "deduction": t.deduction, "deduction_note": t.deduction_note,
            "total": total(t.tx_type, t.amount, t.deduction)}


@router.post("/preview")
def post_preview(request: Request, body: ImportBody = Depends(_body)):
    """Kolom atau urutan tanggal yang tidak dikirim ditebak dari isi file."""
    problem = None
    try:
        headers, rows = importer.read(body.csv)
        columns = body.columns if body.columns is not None else importer.guess_columns(headers)
        time_at = columns.get("time")
        order = body.date_order or importer.guess_order(
            [r[time_at] for r in rows if time_at is not None and 0 <= time_at < len(r)])
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    with _LOCK, request.app.state.session_factory() as s:
        try:
            p = importer.plan(s, body.csv, columns, order)
        except ValueError as e:   # kolom belum lengkap: halaman tetap perlu judul kolomnya
            p, problem = importer.ImportPlan([], [], 0), str(e)
    return {"headers": headers, "columns": columns, "date_order": order, "problem": problem,
            "warnings": p.warnings,
            "ready": len(p.ready), "existing": p.existing, "bad_count": len(p.bad),
            "bad": [{"row": n, "reason": why} for n, why in p.bad[:BAD_SHOWN]],
            "totals": ledger.totals(p.ready), "sample": [_item(t) for t in p.ready[:SAMPLE]]}


@router.post("/commit")
def post_commit(request: Request, body: ImportBody = Depends(_body)):
    with _LOCK, request.app.state.session_factory() as s:
        try:
            p = importer.plan(s, body.csv, body.columns or {}, body.date_order or "")
            added = importer.commit(s, p, _now())
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    return {"added": added, "existing": p.existing, "bad_count": len(p.bad)}

"""REST impor data lama (CSV atau Excel): pratinjau lalu simpan. File dikirim apa adanya di setiap permintaan, hanya
ada di memori selama diproses, dan tidak pernah disimpan."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StrictInt, StrictStr, ValidationError
from starlette.requests import ClientDisconnect

from cashflow import categories, importer, ledger
from cashflow.events import Progress
from cashflow.money import total
from cashflow.timeutil import wib_datetime
from cashflow.web.api import _now, authed, mutating

MAX_BODY = 4 * 1024 * 1024
BAD_SHOWN = 100
SAMPLE = 5
READ_S = 120   # kiriman yang macet tidak boleh menahan giliran impor berikutnya

_EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

router = APIRouter(prefix="/api/import")


class Options(BaseModel):
    """Header X-Import-Options, berisi JSON. Yang tidak dikirim ditebak dari isi file."""
    columns: dict[StrictStr, StrictInt | None] | None = None
    date_order: StrictStr | None = None
    sheet: StrictInt | None = None


async def _turn(request: Request):
    """Satu per satu, dan filenya baru diterima saat gilirannya: dua klik Impor tidak boleh sama-sama menganggap
    datanya baru, dan beberapa file besar tidak boleh menumpuk di memori."""
    async with request.app.state.import_turn:
        yield


async def _file(request: Request, _=Depends(_turn, scope="request")) -> bytes:
    """Dibaca bertahap supaya file yang terlalu besar ditolak sebelum memenuhi memori."""
    raw = bytearray()
    try:
        async with asyncio.timeout(READ_S):
            async for chunk in request.stream():
                raw += chunk
                if len(raw) > MAX_BODY:
                    raise HTTPException(413, "File terlalu besar, maksimal 4 MB")
    except TimeoutError:
        raise HTTPException(408, "Kiriman terlalu lama. Coba lagi.") from None
    except ClientDisconnect:
        raise HTTPException(400, "Kiriman terputus") from None
    return bytes(raw)


def _options(request: Request) -> Options:
    try:
        return Options.model_validate(json.loads(request.headers.get("x-import-options") or "{}"))
    except (ValidationError, ValueError, RecursionError):
        raise HTTPException(422, "Permintaan impor tidak lengkap") from None


def _progress(request: Request) -> Progress:
    return Progress(request.app.state.hub, request.headers.get("x-progress-id"))


def _item(t: ledger.TxInput, names: dict[int, str]) -> dict:
    return {"type": t.tx_type, "occurred_at": f"{wib_datetime(t.occurred_ts):%Y-%m-%dT%H:%M}", "description": t.description,
            "category": names.get(t.category_id), "amount": t.amount, "deduction": t.deduction, "deduction_note": t.deduction_note,
            "total": total(t.tx_type, t.amount, t.deduction)}


@router.get("/template", dependencies=authed)
def get_template(request: Request):
    with request.app.state.session_factory() as s:
        data = importer.template(categories.active(s)[0].name)
    return Response(data, media_type=_EXCEL, headers={
        "Content-Disposition": 'attachment; filename="template-impor-cashflow.xlsx"', "Cache-Control": "no-store"})


@router.post("/preview", dependencies=mutating)
def post_preview(request: Request, data: bytes = Depends(_file), opt: Options = Depends(_options)):
    progress, problem = _progress(request), None
    with request.app.state.session_factory() as s:
        progress("Membaca file")
        try:
            t = importer.open_file(data, opt.sheet, progress)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        columns = opt.columns if opt.columns is not None else importer.guess_columns(t.headers)
        time_at = columns.get("time")
        order = opt.date_order or importer.guess_order(
            [r[time_at] for _, r in t.rows if time_at is not None and 0 <= time_at < len(r)])
        try:
            p = importer.plan(s, t, columns, order, progress)
        except ValueError as e:   # kolom belum lengkap: halaman tetap perlu judul kolomnya
            p, problem = importer.ImportPlan([], [], 0), str(e)
        names = categories.names(s)
    return {"headers": t.headers, "sheets": t.sheets, "sheet": t.sheet, "columns": columns, "date_order": order,
            "problem": problem, "warnings": p.warnings,
            "ready": len(p.ready), "existing": p.existing, "bad_count": len(p.bad),
            "bad": [{"row": n, "reason": why} for n, why in p.bad[:BAD_SHOWN]],
            "totals": ledger.totals(p.ready), "sample": [_item(t, names) for t in p.ready[:SAMPLE]]}


@router.post("/commit", dependencies=mutating)
def post_commit(request: Request, data: bytes = Depends(_file), opt: Options = Depends(_options)):
    progress = _progress(request)
    with request.app.state.session_factory() as s:
        progress("Membaca file")
        try:
            t = importer.open_file(data, opt.sheet, progress)
            p = importer.plan(s, t, opt.columns or {}, opt.date_order or "", progress)
            added = importer.commit(s, p, _now(), progress)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
    return {"added": added, "existing": p.existing, "bad_count": len(p.bad)}

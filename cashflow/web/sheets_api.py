"""REST backup Google Sheets untuk halaman Setting. Isi file kunci tidak pernah ada di balasan, termasuk 422: badan
permintaan dibaca sendiri, karena pesan error bawaan memuat kirimannya."""
from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StringConstraints, ValidationError

from cashflow.db import run_db
from cashflow.sheets import config
from cashflow.sheets.sync import overview
from cashflow.web.api import _now, authed, mutating

router = APIRouter(prefix="/api/sheets")

Year = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}$")]


class SyncBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approve: dict[Year, Annotated[StrictInt, Field(ge=1)]] | None = None   # tahun -> jumlah yang disetujui hilang
    years: Annotated[list[Year], Field(min_length=1)] | None = None               # kosong berarti semua tahun


async def _body(request: Request) -> dict:
    """Badan kosong berarti tidak ada isian."""
    try:
        data = json.loads(await request.body() or b"{}")
    except (ValueError, RecursionError):
        data = None
    if not isinstance(data, dict):
        raise HTTPException(422, "Permintaan harus berupa objek JSON")
    return data


def _view(request: Request, s) -> dict:
    cfg, sheets = config.load(s), request.app.state.sheets
    return {"email": cfg.email, "key_set": bool(cfg.private_key), "key_unreadable": cfg.key_unreadable,
            "auto": cfg.auto, "running": sheets is not None and sheets.running, "years": overview(s, _now())}


@router.get("", dependencies=authed)
def get_sheets(request: Request):
    with request.app.state.session_factory() as s:
        return _view(request, s)


@router.put("", dependencies=mutating)
def put_sheets(request: Request, changes: dict = Depends(_body)):
    with request.app.state.session_factory() as s:
        try:
            config.save(s, changes)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        if request.app.state.sheets is not None:
            request.app.state.sheets.changed()
        return _view(request, s)


def _not_ready(cfg: config.Config) -> str:
    if cfg.key_unreadable:
        return "File kunci tidak bisa dibaca. Unggah ulang file kunci dulu."
    missing = [name for name, ok in (("file kunci", cfg.private_key), ("link spreadsheet", cfg.links)) if not ok]
    return f"Belum bisa sinkron: {' dan '.join(missing)} belum diisi." if missing else ""


@router.post("/sync", dependencies=mutating, status_code=202)
async def post_sync(request: Request, data: dict = Depends(_body)):
    """async: SheetSync.request hanya boleh dipanggil dari event loop. Tidak menunggu sinkron selesai."""
    try:
        body = SyncBody.model_validate(data)
    except ValidationError:
        raise HTTPException(422, "Permintaan sinkron tidak valid: approve berisi pasangan tahun dan jumlah minimal 1, "
                                 "years berisi daftar tahun") from None
    cfg = await run_db(request.app.state.session_factory, config.load)
    years = {int(y) for y in body.years} if body.years else None
    problem = _not_ready(cfg)
    if not problem and years and (no_link := sorted(years - cfg.links.keys())):
        problem = f"Belum bisa sinkron: link spreadsheet {', '.join(map(str, no_link))} belum diisi."
    sheets = request.app.state.sheets
    if problem or sheets is None:
        raise HTTPException(409, problem or "Backup Google Sheets tidak aktif di server ini.")
    sheets.request({int(year): count for year, count in (body.approve or {}).items()}, years)
    return {"ok": True}

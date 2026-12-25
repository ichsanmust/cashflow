"""Baca satu struk dari form web. Tidak menyimpan apa pun: hasilnya hanya mengisi form, pemilik yang menekan Simpan."""
from __future__ import annotations

import asyncio
import hashlib

from fastapi import APIRouter, HTTPException, Request
from starlette.requests import ClientDisconnect

from cashflow import drafts
from cashflow.ai import connections, images, receipt
from cashflow.db import run_db
from cashflow.events import Progress
from cashflow.models import Draft
from cashflow.timeutil import wib_datetime
from cashflow.web.api import _now, mutating

router = APIRouter(prefix="/api")


async def _file(request: Request) -> bytes:
    """Dibaca bertahap supaya file yang terlalu besar ditolak sebelum memenuhi memori."""
    out = bytearray()
    try:
        async for chunk in request.stream():
            out += chunk
            if len(out) > images.MAX_BYTES:
                raise HTTPException(413, images.TOO_BIG_FILE)
    except ClientDisconnect:   # form ditutup saat file masih dikirim
        raise HTTPException(400, "Kiriman terputus") from None
    return bytes(out)


@router.post("/receipt", dependencies=mutating)
async def post_receipt(request: Request):
    """Isi permintaan: file gambar atau PDF apa adanya."""
    data, now = await _file(request), _now()
    source_hash = hashlib.sha256(data).hexdigest()
    progress = Progress(request.app.state.hub, request.headers.get("x-progress-id"))
    try:
        progress("Menyiapkan gambar")
        parts = await asyncio.to_thread(images.prepare, data)
        progress("AI sedang membaca")
        r = await connections.read_active(request.app.state.session_factory, parts, now, source_hash)
    except images.Unsupported as e:
        raise HTTPException(422, str(e)) from None
    except receipt.NotConfigured as e:
        raise HTTPException(422, str(e)) from None
    except receipt.ReadFailed as e:
        raise HTTPException(502, f"File gagal dibaca ({e}). Coba lagi, atau isi sendiri.") from None
    d = Draft(created_ts=now)
    drafts.take(d, r, source_hash)
    d.printed_total, d.time_guessed = None, False   # dua peringatan ini dibuat di form, mengikuti isian terakhir
    notes = await run_db(request.app.state.session_factory, lambda s: drafts.warnings(s, d))
    if d.tx_type is None:
        notes.insert(0, "Pilih Pemasukan atau Pengeluaran")
    if d.amount is None:
        notes.insert(0, "Nilai tidak terbaca, isi sendiri")
    if r.occurred_ts is None:
        notes.append("Waktu tidak terbaca, periksa sendiri")
    return {"type": d.tx_type, "occurred_at": None if r.occurred_ts is None else f"{wib_datetime(r.occurred_ts):%Y-%m-%dT%H:%M}",
            "description": "" if d.description == receipt.NO_DESCRIPTION else d.description, "amount": d.amount,
            "deduction": d.deduction, "deduction_note": d.deduction_note, "printed_total": r.printed_total, "sender_fee": d.sender_fee,
            "source_hash": d.source_hash, "notes": notes}

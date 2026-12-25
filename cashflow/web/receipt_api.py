"""Baca satu struk dari form web. Tidak menyimpan apa pun: hasilnya hanya mengisi form, pemilik yang menekan Simpan."""
from __future__ import annotations

import asyncio
import hashlib

from fastapi import APIRouter, HTTPException, Request

from cashflow import drafts
from cashflow.ai import images, receipt
from cashflow.models import Draft
from cashflow.settings_store import load_settings
from cashflow.timeutil import wib_datetime
from cashflow.web.api import _now, mutating

router = APIRouter(prefix="/api")


async def _file(request: Request) -> bytes:
    """Dibaca bertahap supaya file yang terlalu besar ditolak sebelum memenuhi memori."""
    out = bytearray()
    async for chunk in request.stream():
        out += chunk
        if len(out) > images.MAX_BYTES:
            raise HTTPException(413, images.TOO_BIG_FILE)
    return bytes(out)


@router.post("/receipt", dependencies=mutating)
async def post_receipt(request: Request):
    """Isi permintaan: file gambar atau PDF apa adanya."""
    data, now = await _file(request), _now()
    with request.app.state.session_factory() as s:
        st = load_settings(s)
    try:
        parts = await asyncio.to_thread(images.prepare, data)
        r = await receipt.read(st, parts, now)
    except images.Unsupported as e:
        raise HTTPException(422, str(e)) from None
    except receipt.NotConfigured:
        raise HTTPException(422, "Koneksi AI belum diisi. Lengkapi di menu Setting.") from None
    except receipt.ReadFailed as e:
        raise HTTPException(502, f"File gagal dibaca ({e}). Coba lagi, atau isi sendiri.") from None
    d = Draft(created_ts=now)
    drafts.take(d, r, hashlib.sha256(data).hexdigest())
    with request.app.state.session_factory() as s:
        notes = drafts.warnings(s, d)
    if d.tx_type is None:
        notes.insert(0, "Pilih Pemasukan atau Pengeluaran")
    if d.amount is None:
        notes.insert(0, "Nilai tidak terbaca, isi sendiri")
    return {"type": d.tx_type, "occurred_at": f"{wib_datetime(d.occurred_ts):%Y-%m-%dT%H:%M}",
            "description": "" if d.description == receipt.NO_DESCRIPTION else d.description, "amount": d.amount,
            "deduction": d.deduction, "deduction_note": d.deduction_note, "source_hash": d.source_hash, "notes": notes}

"""Token yang dipakai untuk membaca gambar, dicatat per panggilan AI: yang gagal dibaca atau tidak jadi disimpan pun ditagih."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from cashflow.db import run_db
from cashflow.ledger import year_range
from cashflow.models import AIUsage
from cashflow.timeutil import wib_datetime

log = logging.getLogger(__name__)

_MAX = 1_000_000_000


def _count(value) -> int | None:
    """None: penyedia tidak melaporkannya."""
    return value if type(value) is int and 0 <= value <= _MAX else None


async def record(session_factory, model: str, input_tokens, output_tokens, now: int, source_hash: str | None = None) -> None:
    """Gagal mencatat tidak boleh menggagalkan pembacaan struknya."""
    try:
        def save(s):
            s.add(AIUsage(ts=now, model=model, input_tokens=_count(input_tokens), output_tokens=_count(output_tokens),
                          source_hash=source_hash))
            s.commit()
        await run_db(session_factory, save)
    except Exception:
        log.exception("pemakaian token tidak tercatat")


def _sum(rows: list[AIUsage]) -> dict:
    return {"calls": len(rows), "input": sum(r.input_tokens or 0 for r in rows), "output": sum(r.output_tokens or 0 for r in rows),
            "unknown": sum(r.input_tokens is None or r.output_tokens is None for r in rows)}


def by_file(s: Session, hashes: set[str]) -> dict[str, dict]:
    """Pemakaian per file gambar, semua pembacaannya dijumlahkan. File yang tidak tercatat berisi calls 0."""
    rows: dict[str, list[AIUsage]] = {h: [] for h in hashes}
    if hashes:
        for r in s.scalars(select(AIUsage).where(AIUsage.source_hash.in_(hashes))):
            rows[r.source_hash].append(r)
    return {h: _sum(rows[h]) for h in rows}


def year(s: Session, y: int) -> dict:
    """Setahun dan per bulan (hanya yang ada isinya), menurut waktu gambarnya dikirim."""
    start, end = year_range(y)
    months: dict[int, list[AIUsage]] = {}
    rows = list(s.scalars(select(AIUsage).where(AIUsage.ts >= start, AIUsage.ts < end)))
    for r in rows:
        months.setdefault(wib_datetime(r.ts).month, []).append(r)
    return {**_sum(rows), "months": [{"month": m, **_sum(months[m])} for m in sorted(months)]}

"""Widget iPhone: token baca-saja dan isi widget. Yang disimpan hanya sha256 token, di tabel settings."""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets

from sqlalchemy.orm import Session

from cashflow import ledger
from cashflow.models import Setting
from cashflow.money import total
from cashflow.timeutil import wib_datetime

KEY = "widget_token"
LATEST = 3


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _saved(s: Session) -> dict | None:
    row = s.get(Setting, KEY)
    return None if row is None else json.loads(row.value)


def create(s: Session, now: int) -> str:
    """Token baru; yang lama langsung tidak berlaku. Nilainya hanya ada di balasan ini."""
    token = secrets.token_urlsafe(32)
    s.merge(Setting(key=KEY, value=json.dumps({"hash": _hash(token), "created_ts": now})))
    s.commit()
    return token


def revoke(s: Session) -> None:
    row = s.get(Setting, KEY)
    if row is not None:
        s.delete(row)
        s.commit()


def status(s: Session) -> dict:
    saved = _saved(s)
    return {"active": saved is not None,
            "created_at": wib_datetime(saved["created_ts"]).strftime("%Y-%m-%dT%H:%M") if saved else None}


def valid(s: Session, token: str) -> bool:
    saved = _saved(s)
    return saved is not None and hmac.compare_digest(_hash(token), saved["hash"])


def data(s: Session, now: int) -> dict:
    """Angkanya sama dengan kartu bulan berjalan dan transaksi terakhir di Resume."""
    m = ledger.current_month(s, now)
    return {"month": m["month"], "day": m["day"], "in": m["in"], "out": m["out"], "net": m["net"],
            "prev_out": m["prev"]["out"],
            "latest": [{"type": t.tx_type, "description": t.description, "total": total(t.tx_type, t.amount, t.deduction)}
                       for t in ledger.latest(s, LATEST)]}

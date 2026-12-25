"""Pengaturan dari halaman Setting (tabel settings) dan state kecil aplikasi (tabel bot_state).
Token bot disimpan terenkripsi; tidak ada rahasia yang dikirim balik ke browser. Koneksi AI: cashflow/ai/connections.py."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields

from sqlalchemy.orm import Session

from cashflow import secret_box
from cashflow.models import BotState, Setting


@dataclass
class AppSettings:
    telegram_bot_token: str = ""          # rahasia, terenkripsi
    telegram_chat_id: str = ""            # disembunyikan dari browser
    bot_enabled: bool = False
    unreadable: frozenset = frozenset()   # bukan setting: rahasia tersimpan yang tidak bisa dibuka


_NAMES = tuple(f.name for f in fields(AppSettings) if f.name != "unreadable")
_ENCRYPTED = ("telegram_bot_token",)
_HIDDEN = (*_ENCRYPTED, "telegram_chat_id")
_TOKEN_RE = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{20,64}", re.ASCII)
_CHAT_RE = re.compile(r"[1-9]\d{0,19}", re.ASCII)    # angka positif: hanya chat pribadi


def _validate(key: str, value):
    """Pesan error tidak pernah memuat nilainya."""
    if key == "bot_enabled":
        if not isinstance(value, bool):
            raise ValueError(f"{key}: harus boolean")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{key}: harus teks")
    value = value.strip()
    if value == "":
        return value   # kosong menghapus nilainya
    if key == "telegram_bot_token" and not _TOKEN_RE.fullmatch(value):
        raise ValueError(f"{key}: format token tidak dikenal (contoh 123456:ABC...)")
    if key == "telegram_chat_id" and not _CHAT_RE.fullmatch(value):
        raise ValueError(f"{key}: harus angka positif (chat pribadi)")
    return value


def _get(session: Session, key: str, default):
    row = session.get(Setting, key)
    return default if row is None else json.loads(row.value)


def load_settings(session: Session) -> AppSettings:
    st, unreadable = AppSettings(), set()
    for name in _NAMES:
        value = _get(session, name, getattr(st, name))
        if name in _ENCRYPTED and value:
            try:
                value = secret_box.decrypt(value)
            except secret_box.SecretUnreadable:
                value = ""
                unreadable.add(name)
        setattr(st, name, value)
    st.unreadable = frozenset(unreadable)
    return st


def public_settings(st: AppSettings) -> dict:
    """Yang boleh dilihat browser: rahasia diganti tanda terisi (token juga 4 karakter terakhir)."""
    out = {name: getattr(st, name) for name in _NAMES if name not in _HIDDEN}
    for name in _HIDDEN:
        out[f"{name}_set"] = bool(getattr(st, name))
    for name in _ENCRYPTED:
        value = getattr(st, name)
        out[f"{name}_hint"] = f"…{value[-4:]}" if value else ""
    for name in st.unreadable:
        out[f"{name}_unreadable"] = True
    return out


def save_settings(session: Session, changes: dict) -> AppSettings:
    """Semua nilai diperiksa dulu; satu yang salah berarti tidak ada yang ditulis."""
    clean = {}
    for key, value in changes.items():
        if key not in _NAMES:
            raise ValueError(f"{key}: pengaturan tidak dikenal")
        clean[key] = _validate(key, value)

    for key in _ENCRYPTED:
        if clean.get(key):
            try:
                clean[key] = secret_box.encrypt(clean[key])
            except secret_box.SecretUnreadable as e:
                raise ValueError(f"{key}: tidak bisa dienkripsi: {e}") from None

    for key, value in clean.items():
        session.merge(Setting(key=key, value=json.dumps(value)))
    session.commit()
    return load_settings(session)


def get_state(session: Session, key: str, default=None):
    row = session.get(BotState, key)
    return default if row is None else json.loads(row.value)


def set_state(session: Session, key: str, value) -> None:
    session.merge(BotState(key=key, value=json.dumps(value)))
    session.commit()

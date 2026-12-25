"""Pengaturan dari halaman Setting (tabel settings) dan state kecil aplikasi (tabel bot_state).
Token bot dan API key disimpan terenkripsi; tidak ada rahasia yang dikirim balik ke browser."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, fields
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from cashflow import secret_box
from cashflow.models import BotState, Setting


@dataclass
class AppSettings:
    telegram_bot_token: str = ""          # rahasia, terenkripsi
    telegram_chat_id: str = ""            # disembunyikan dari browser
    bot_enabled: bool = False
    owner_names: str = ""                 # nama pemilik di struk, dipisah koma
    ai_kind: str = "openai"
    ai_base_url: str = ""                 # dalam bentuk yang dipakai klien ai_kind
    ai_model: str = ""
    ai_api_key: str = ""                  # rahasia, terenkripsi
    unreadable: frozenset = frozenset()   # bukan setting: rahasia tersimpan yang tidak bisa dibuka


_NAMES = tuple(f.name for f in fields(AppSettings) if f.name != "unreadable")
_ENCRYPTED = ("telegram_bot_token", "ai_api_key")
_HIDDEN = (*_ENCRYPTED, "telegram_chat_id")
_KINDS = ("openai", "anthropic")
_CHAT_PATH = "/chat/completions"
_TOKEN_RE = re.compile(r"\d{5,15}:[A-Za-z0-9_-]{20,64}", re.ASCII)
_CHAT_RE = re.compile(r"[1-9]\d{0,19}", re.ASCII)    # angka positif: hanya chat pribadi
_KEY_RE = re.compile(r"[\x21-\x7e]{8,500}")
_MAX_LEN = {"owner_names": 255, "ai_model": 100, "ai_base_url": 200}


def _validate(key: str, value):
    """Pesan error tidak pernah memuat nilainya."""
    if key == "bot_enabled":
        if not isinstance(value, bool):
            raise ValueError(f"{key}: harus boolean")
        return value
    if not isinstance(value, str):
        raise ValueError(f"{key}: harus teks")
    value = value.strip()
    if key == "ai_kind":
        if value not in _KINDS:
            raise ValueError(f"{key}: pilih openai atau anthropic")
        return value
    if value == "":
        return value   # kosong menghapus nilainya
    if key == "telegram_bot_token" and not _TOKEN_RE.fullmatch(value):
        raise ValueError(f"{key}: format token tidak dikenal (contoh 123456:ABC...)")
    if key == "telegram_chat_id" and not _CHAT_RE.fullmatch(value):
        raise ValueError(f"{key}: harus angka positif (chat pribadi)")
    if key == "ai_api_key" and not _KEY_RE.fullmatch(value):
        raise ValueError(f"{key}: format tidak dikenali")
    if key in _MAX_LEN and (len(value) > _MAX_LEN[key] or not value.isprintable()):
        raise ValueError(f"{key}: teks maks {_MAX_LEN[key]} karakter")
    return value


def _url(kind: str, raw: str) -> str:
    """Alamat dasar maupun alamat lengkap diterima; disimpan dalam bentuk yang dipakai kliennya."""
    try:
        u = urlsplit(raw)
        ok = u.scheme == "https" and "." in (u.hostname or "") and not (u.username or u.password or u.query or u.fragment)
        _ = u.port
        httpx.URL(raw)  # menolak host yang tidak bisa dihubungi
    except (ValueError, httpx.InvalidURL):
        ok = False
    if not ok or re.search(r"\s", raw):
        raise ValueError("ai_base_url: harus alamat https://")
    url = raw.rstrip("/").removesuffix(_CHAT_PATH)
    if kind == "openai":
        return url + _CHAT_PATH
    return re.sub(r"/v1(/messages)?$", "", url)  # SDK menambahkan /v1/messages sendiri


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
    """Yang boleh dilihat browser: rahasia diganti tanda terisi (token dan API key juga 4 karakter terakhir)."""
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

    old_url = _get(session, "ai_base_url", "")
    old_kind = _get(session, "ai_kind", AppSettings.ai_kind)
    kind = clean.get("ai_kind", old_kind)
    if "ai_base_url" in clean or kind != old_kind:
        url = clean.get("ai_base_url", old_url)
        url = clean["ai_base_url"] = _url(kind, url) if url else ""
        # key lama tidak boleh ikut terkirim ke server lain (dicek dari yang tersimpan, terbaca atau tidak)
        if (url and urlsplit(url).netloc != urlsplit(old_url).netloc
                and "ai_api_key" not in clean and _get(session, "ai_api_key", "")):
            raise ValueError("ai_api_key: isi ulang karena alamat servernya berubah")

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


def owner_list(st: AppSettings) -> list[str]:
    return [name.strip() for name in st.owner_names.split(",") if name.strip()]


def get_state(session: Session, key: str, default=None):
    row = session.get(BotState, key)
    return default if row is None else json.loads(row.value)


def set_state(session: Session, key: str, value) -> None:
    session.merge(BotState(key=key, value=json.dumps(value)))
    session.commit()

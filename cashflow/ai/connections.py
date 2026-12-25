"""Koneksi AI yang dikelola di halaman Setting: nama, tipe API, alamat, model, mode berpikir, dan API key terenkripsi.
Satu koneksi aktif dipakai untuk membaca struk; menggantinya berlaku di gambar berikutnya tanpa restart.
API key tidak pernah dikirim balik ke browser."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from cashflow import secret_box
from cashflow.ai import receipt, usage
from cashflow.ai.llm import AnthropicClient, LLMClient
from cashflow.ai.receipt import NotConfigured, Receipt
from cashflow.db import run_db
from cashflow.models import AIConnection, Setting

KINDS = {"openai": LLMClient, "anthropic": AnthropicClient}
THINKING = ("auto", "on", "off")
ACTIVE_KEY = "ai_connection_id"   # di tabel settings
_CHAT_PATH = "/chat/completions"
_KEY_RE = re.compile(r"[\x21-\x7e]{8,500}")


# ---- validasi: pesan error tidak pernah memuat nilainya ---------------------------------------
def _text(data: dict, key: str, limit: int) -> str:
    v = data.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ValueError(f"{key}: wajib diisi")
    v = v.strip()
    if len(v) > limit or not v.isprintable():
        raise ValueError(f"{key}: teks maks {limit} karakter")
    return v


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
        raise ValueError("base_url: harus alamat https://")
    url = raw.rstrip("/").removesuffix(_CHAT_PATH)
    if kind == "openai":
        return url + _CHAT_PATH
    return re.sub(r"/v1(/messages)?$", "", url)  # SDK menambahkan /v1/messages sendiri


def _clean(data: dict) -> dict:
    kind, thinking = data.get("kind"), data.get("thinking")
    if not isinstance(kind, str) or kind not in KINDS:
        raise ValueError("kind: pilih openai atau anthropic")
    if not isinstance(thinking, str) or thinking not in THINKING:
        raise ValueError("thinking: pilih auto, on, atau off")
    return {"name": _text(data, "name", 60), "kind": kind, "base_url": _url(kind, _text(data, "base_url", 200)),
            "model": _text(data, "model", 100), "thinking": thinking}


def _clean_key(raw) -> str:
    if raw is None or raw == "":
        return ""
    if not isinstance(raw, str) or not _KEY_RE.fullmatch(raw.strip()):
        raise ValueError("api_key: format tidak dikenali")
    return raw.strip()


# ---- kelola -----------------------------------------------------------------------------------
def get(s: Session, conn_id: int) -> AIConnection:
    c = s.get(AIConnection, conn_id)
    if c is None:
        raise LookupError("koneksi tidak ditemukan")
    return c


def active_id(s: Session) -> int | None:
    row = s.get(Setting, ACTIVE_KEY)
    return None if row is None else json.loads(row.value)


def _use(s: Session, c: AIConnection) -> None:
    s.merge(Setting(key=ACTIVE_KEY, value=json.dumps(c.id)))


def save(s: Session, data: dict, conn_id: int | None = None) -> AIConnection:
    """Tambah (conn_id None) atau ubah. API key kosong saat mengubah = tetap memakai yang tersimpan.
    Koneksi pertama langsung dipakai."""
    c = AIConnection() if conn_id is None else get(s, conn_id)
    clean, key = _clean(data), _clean_key(data.get("api_key"))
    same = s.query(AIConnection).filter(func.lower(AIConnection.name) == clean["name"].lower()).first()
    if same is not None and same.id != conn_id:
        raise ValueError("name: sudah dipakai koneksi lain")
    if not key:
        if conn_id is None:
            raise ValueError("api_key: wajib diisi")
        if urlsplit(clean["base_url"]).netloc != urlsplit(c.base_url).netloc:
            # key lama tidak boleh ikut terkirim ke server lain
            raise ValueError("api_key: isi ulang karena alamat servernya berubah")
    else:
        try:
            c.api_key_enc = secret_box.encrypt(key)
        except secret_box.SecretUnreadable as e:
            raise ValueError(f"api_key: tidak bisa dienkripsi: {e}") from None
    for k, v in clean.items():
        setattr(c, k, v)
    s.add(c)
    try:
        s.flush()
    except IntegrityError:   # MySQL juga menyamakan huruf beraksen
        s.rollback()
        raise ValueError("name: sudah dipakai koneksi lain") from None
    if active_id(s) is None:
        _use(s, c)
    s.commit()
    return c


def activate(s: Session, conn_id: int) -> AIConnection:
    c = get(s, conn_id)
    client_for(c)  # API key harus terbaca
    _use(s, c)
    s.commit()
    return c


def delete(s: Session, conn_id: int) -> None:
    c = get(s, conn_id)
    if c.id == active_id(s):
        raise ValueError("koneksi ini sedang dipakai; pakai koneksi lain dulu")
    s.delete(c)
    s.commit()


def _readable(c: AIConnection) -> bool:
    try:
        secret_box.decrypt(c.api_key_enc)
    except secret_box.SecretUnreadable:
        return False
    return True


def public(s: Session) -> list[dict]:
    now = active_id(s)
    return [{"id": c.id, "name": c.name, "kind": c.kind, "base_url": c.base_url, "model": c.model,
             "thinking": c.thinking, "active": c.id == now, "key_ok": _readable(c)}
            for c in s.query(AIConnection).order_by(AIConnection.id)]


# ---- pakai ------------------------------------------------------------------------------------
def client_for(c: AIConnection):
    try:
        key = secret_box.decrypt(c.api_key_enc)
    except secret_box.SecretUnreadable:
        raise NotConfigured(f"API key koneksi AI {c.name} tidak terbaca. Isi ulang di menu Setting.") from None
    return KINDS[c.kind](c.base_url, key, thinking=c.thinking)


async def read_active(session_factory, images: list[bytes], now: int, source_hash: str | None = None) -> Receipt:
    """Baca struk dengan koneksi yang sedang dipakai. Database tidak ditahan selama menunggu AI."""
    def load(s):
        cid = active_id(s)
        c = None if cid is None else s.get(AIConnection, cid)
        if c is None:
            raise NotConfigured("Koneksi AI belum diisi. Lengkapi di menu Setting.")
        return client_for(c), c.model
    client, model = await run_db(session_factory, load)
    return await receipt.read(client, model, images, now,
                              on_usage=lambda i, o: usage.record(session_factory, model, i, o, now, source_hash))

"""Tes koneksi untuk halaman Setting: kirim satu pesan Telegram.
Hasilnya tidak pernah memuat token atau chat id: error hanya menyebut status HTTP, pesan Telegram
(sudah disensor), atau nama exception."""
from __future__ import annotations

import httpx

TELEGRAM_API = "https://api.telegram.org"
TIMEOUT_S = 30
DETAIL_MAX = 200
TEST_TEXT = "Notifikasi dari Cashflow akan masuk ke chat ini."


def _scrub(text: str, *secrets: str) -> str:
    for s in secrets:
        text = text.replace(s, "***")
    return text[:DETAIL_MAX]


def _provider_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
    except ValueError:
        return ""
    if not isinstance(data, dict):
        return ""
    return str(data.get("description") or "")


async def check_telegram(token: str, chat_id: str, http: httpx.AsyncClient | None = None) -> dict:
    if not token or not chat_id:
        return {"ok": False, "detail": "Token bot / chat id Telegram belum diisi di Setting."}
    url = f"{TELEGRAM_API}/bot{token}/sendMessage"
    data = {"chat_id": chat_id, "text": TEST_TEXT}
    try:
        if http is not None:
            resp = await http.post(url, data=data, timeout=TIMEOUT_S)
        else:
            async with httpx.AsyncClient(timeout=TIMEOUT_S) as c:
                resp = await c.post(url, data=data)
    except httpx.HTTPError as e:
        return {"ok": False, "detail": f"Gagal menghubungi Telegram: {type(e).__name__}"}
    if resp.status_code != 200:
        msg = _scrub(_provider_message(resp), token, chat_id)
        return {"ok": False, "detail": f"Telegram HTTP {resp.status_code}" + (f": {msg}" if msg else "")}
    return {"ok": True, "detail": "Pesan tes terkirim. Cek chat Telegram Anda."}

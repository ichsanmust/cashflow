"""Tes koneksi untuk halaman Setting: kirim satu pesan Telegram, dan minta AI membaca satu gambar contoh.
Hasilnya tidak pernah memuat token atau chat id: error hanya menyebut status HTTP, pesan Telegram
(sudah disensor), atau nama exception."""
from __future__ import annotations

from io import BytesIO

import httpx
from PIL import Image, ImageDraw, ImageFont

from cashflow.ai import receipt
from cashflow.money import format_rp
from cashflow.settings_store import AppSettings

TELEGRAM_API = "https://api.telegram.org"
TIMEOUT_S = 30
DETAIL_MAX = 200
SAMPLE_AMOUNT = 12_345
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


def _sample_receipt() -> bytes:
    im = Image.new("RGB", (600, 260), "white")
    font = ImageFont.load_default(size=40)
    ImageDraw.Draw(im).multiline_text((40, 40), f"TOKO CONTOH\n\nTOTAL  {format_rp(SAMPLE_AMOUNT)}", "black", font=font)
    out = BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


async def check_ai(st: AppSettings, now: int, client=None) -> dict:
    """Berhasil hanya bila nominal di gambar contoh terbaca benar: model tanpa kemampuan gambar tetap bisa
    menjawab, tetapi angkanya salah atau kosong."""
    try:
        r = await receipt.read(st, [_sample_receipt()], now, client=client)
    except receipt.NotConfigured as e:
        return {"ok": False, "detail": str(e)}
    except receipt.ReadFailed as e:
        return {"ok": False, "detail": f"Tes gagal: {e}" + (f": {e.detail}" if e.detail else "")}
    if r.amount != SAMPLE_AMOUNT:
        return {"ok": False, "detail": "AI menjawab, tetapi salah membaca gambar contoh. Pilih model yang bisa membaca gambar."}
    return {"ok": True, "detail": "AI membaca gambar contoh dengan benar."}

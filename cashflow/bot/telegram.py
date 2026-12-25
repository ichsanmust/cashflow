"""Bot API Telegram seperlunya. URL-nya memuat token, jadi error hanya menyebut status HTTP, pesan Telegram
(sudah disensor), atau nama exception."""
from __future__ import annotations

import asyncio
import html

import httpx

from cashflow.ai.images import MAX_BYTES

API = "https://api.telegram.org"
TIMEOUT_S = 30
RETRY_PAUSES = (1, 3)      # detik; pesan dan tombol diulang sebentar sebelum menyerah
MAX_RETRY_AFTER_S = 30

Buttons = list[list[tuple[str, str]]]   # baris berisi (label, data)


class TelegramError(Exception):
    """`status` 0 berarti Telegram tidak terhubung."""

    def __init__(self, status: int, detail: str, retry_after: int = 0):
        super().__init__(f"Telegram HTTP {status}: {detail}" if status else f"Gagal menghubungi Telegram: {detail}")
        self.status, self.detail, self.retry_after = status, detail, retry_after

    @property
    def transient(self) -> bool:
        return self.status == 0 or self.status == 429 or self.status >= 500


def _keyboard(buttons: Buttons | None) -> dict:
    return {"inline_keyboard": [[{"text": t, "callback_data": d} for t, d in row] for row in buttons or []]}


class Telegram:
    def __init__(self, token: str, http: httpx.AsyncClient | None = None):
        self._token = token
        self._own = http is None
        self._http = http or httpx.AsyncClient(timeout=TIMEOUT_S)

    def __repr__(self) -> str:
        return "Telegram()"

    async def aclose(self) -> None:
        if self._own:
            await self._http.aclose()

    async def _once(self, method: str, payload: dict, timeout: float):
        try:
            resp = await self._http.post(f"{API}/bot{self._token}/{method}", json=payload, timeout=timeout)
        except httpx.HTTPError as e:
            raise TelegramError(0, type(e).__name__) from None
        try:
            data = resp.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            data = {}
        if resp.status_code != 200 or not data.get("ok"):
            detail = str(data.get("description") or "").replace(self._token, "***")[:200]
            retry = (data.get("parameters") or {}).get("retry_after")
            status = resp.status_code if resp.status_code != 200 else 502
            raise TelegramError(status, detail, retry if type(retry) is int else 0)
        return data.get("result")

    async def _call(self, method: str, payload: dict):
        for pause in RETRY_PAUSES:
            try:
                return await self._once(method, payload, TIMEOUT_S)
            except TelegramError as e:
                if not e.transient or e.retry_after > MAX_RETRY_AFTER_S:
                    raise
                await asyncio.sleep(max(pause, e.retry_after))
        return await self._once(method, payload, TIMEOUT_S)

    async def get_updates(self, offset: int | None, timeout: int) -> list[dict]:
        payload = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
        if offset is not None:
            payload["offset"] = offset
        return await self._once("getUpdates", payload, timeout + 10) or []

    @staticmethod
    def _message(chat_id: int, text: str, buttons: Buttons | None, pre: bool) -> dict:
        out = {"chat_id": chat_id, "text": text, "reply_markup": _keyboard(buttons)}
        if pre:   # huruf selebar sama, supaya titik dua di kartu lurus
            out |= {"text": f"<pre>{html.escape(text, quote=False)}</pre>", "parse_mode": "HTML"}
        return out

    async def send(self, chat_id: int, text: str, buttons: Buttons | None = None, pre: bool = False) -> int:
        payload = self._message(chat_id, text, buttons, pre)
        if not buttons:
            del payload["reply_markup"]
        return (await self._call("sendMessage", payload))["message_id"]

    async def edit(self, chat_id: int, message_id: int, text: str, buttons: Buttons | None = None,
                   pre: bool = False) -> None:
        try:
            await self._call("editMessageText", self._message(chat_id, text, buttons, pre) | {"message_id": message_id})
        except TelegramError as e:
            if "message is not modified" not in e.detail:
                raise

    async def answer(self, callback_id: str, text: str = "") -> None:
        try:
            await self._call("answerCallbackQuery", {"callback_query_id": callback_id, "text": text[:200]})
        except TelegramError as e:
            if e.status != 400:   # 400: tombol ditekan terlalu lama yang lalu; jawabannya hanya hiasan
                raise

    async def download(self, file_id: str) -> bytes:
        """Isi file, dibaca paling banyak sedikit di atas batas supaya file besar tidak memenuhi memori."""
        info = await self._call("getFile", {"file_id": file_id})
        path = (info or {}).get("file_path")
        if not path:
            raise TelegramError(400, "file tidak tersedia")
        out = bytearray()
        try:
            async with self._http.stream("GET", f"{API}/file/bot{self._token}/{path}", timeout=TIMEOUT_S) as resp:
                if resp.status_code != 200:
                    # getFile baru saja berhasil, jadi 404 di sini soal filenya, bukan tokennya
                    lasting = resp.status_code < 500 and resp.status_code not in (401, 429)
                    raise TelegramError(400 if lasting else resp.status_code, "file tidak bisa diambil")
                async for chunk in resp.aiter_bytes():
                    out += chunk
                    if len(out) > MAX_BYTES:
                        break
        except httpx.HTTPError as e:   # getFile baru saja berhasil, jadi bukan soal koneksi secara umum
            raise TelegramError(504, type(e).__name__) from None
        return bytes(out)

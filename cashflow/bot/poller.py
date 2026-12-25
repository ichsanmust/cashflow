"""Long polling Telegram di dalam proses web. Setting dibaca ulang setiap putaran, jadi token dan saklar berlaku
tanpa restart. Tidak ada error yang boleh menghentikan putarannya."""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from cashflow import drafts
from cashflow.bot.handler import Handler
from cashflow.bot.telegram import Telegram, TelegramError
from cashflow.db import DB_DOWN, run_db
from cashflow.settings_store import get_state, load_settings, set_state

log = logging.getLogger(__name__)

POLL_TIMEOUT_S = 25
IDLE_S = 3               # jeda melihat ulang setting saat bot mati atau token salah
CONFLICT_S = 30
BAD_TOKEN_S = 300        # token yang ditolak dicoba lagi: penolakannya bisa hanya gangguan sesaat
MAX_PAUSE_S = 60
MAX_TRIES = 5            # satu update yang terus gagal akhirnya dilewati
CLEANUP_S = 86400
CONFLICT = "Token ini sedang dipakai app lain. Matikan Bot aktif di salah satunya."
BAD_TOKEN = "Token bot ditolak Telegram. Periksa token di Setting."


def _bot_id(token: str) -> str:
    return token.split(":")[0]


class Poller:
    on_change = None   # dipanggil tanpa argumen setiap status berubah

    def __init__(self, session_factory, http: httpx.AsyncClient | None = None, sleep=asyncio.sleep, make_handler=Handler):
        self._sf = session_factory
        self._http = http
        self._sleep = sleep
        self._make_handler = make_handler
        self._state, self._detail = "off", ""
        self._task: asyncio.Task | None = None
        self._reader: asyncio.Task | None = None
        self._token = ""
        self._tg: Telegram | None = None
        self._handler: Handler | None = None
        self._offset: int | None = None
        self._pause = 1
        self._tries: tuple[int, int] = (0, 0)   # (update_id, berapa kali gagal)
        self._cleaned = float("-inf")
        self._rejected = 0.0

    def status(self) -> dict:
        return {"state": self._state, "detail": self._detail}

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        await self._disconnect()
        self._set("off")

    def _set(self, state: str, detail: str = "") -> None:
        if state != self._state:
            log.info("bot Telegram: %s", state)
        changed = (state, detail) != (self._state, self._detail)
        self._state, self._detail = state, detail
        if changed and self.on_change:
            self.on_change()

    async def _run(self) -> None:
        while True:
            try:
                await self._round()
            except TelegramError as e:
                await self._telegram_failed(e)
            except Exception:
                log.exception("putaran bot gagal")
                self._set("error", "Terjadi kesalahan. Dicoba lagi otomatis; rinciannya di log.")
                await self._back_off()

    async def _telegram_failed(self, e: TelegramError) -> None:
        if e.status in (401, 404):   # 404: bentuk tokennya salah
            self._set("bad_token", BAD_TOKEN)
            self._rejected = time.monotonic()
        elif e.status == 409:
            self._set("conflict", CONFLICT)
            await self._sleep(CONFLICT_S)
        else:
            log.warning("bot Telegram: %s", e)
            self._set("error", f"{e}. Dicoba lagi otomatis.")
            await self._back_off(e.retry_after)

    async def _back_off(self, at_least: int = 0) -> None:
        pause, self._pause = max(self._pause, at_least), min(self._pause * 2, MAX_PAUSE_S)
        await self._sleep(pause)

    async def _wanted_token(self) -> str:
        st = await run_db(self._sf, load_settings)
        return st.telegram_bot_token if st.bot_enabled else ""

    async def _round(self) -> None:
        await self._cleanup()
        token = await self._wanted_token()
        if token != self._token:
            await self._disconnect()
            if token:
                await self._connect(token)
        if not token:
            self._set("off")
            return await self._sleep(IDLE_S)
        if self._state == "bad_token" and time.monotonic() - self._rejected < BAD_TOKEN_S:
            return await self._sleep(IDLE_S)
        # belum pernah terhubung: jangan menunggu pesan dulu, supaya status di Setting cepat benar
        updates = await self._tg.get_updates(self._offset, POLL_TIMEOUT_S if self._state == "ok" else 0)
        self._set("ok")
        if self._offset is not None:
            # Offset sudah diterima Telegram, jadi tidak perlu lagi. Menyimpannya terus berbahaya: setelah seminggu
            # sepi, nomor update berikutnya acak dan bisa lebih kecil.
            await self._save_offset(None)
        if updates and await self._wanted_token() != token:
            return   # setting berubah saat menunggu; pesannya masih ditahan Telegram
        for update in updates:
            await self._handle(update)
        self._pause = 1

    async def _handle(self, update: dict) -> None:
        update_id = update["update_id"]
        try:
            await self._handler.handle(update)
        except Exception as e:
            if isinstance(e, TelegramError) and e.status == 401:
                raise
            again = isinstance(e, DB_DOWN) or (isinstance(e, TelegramError) and e.transient)
            count = self._tries[1] + 1 if self._tries[0] == update_id else 1
            self._tries = (update_id, count)
            if again and count < MAX_TRIES:
                raise
            if isinstance(e, TelegramError):
                log.warning("satu pesan dilewati: %s", e)
            else:
                log.exception("satu pesan dilewati")
            try:
                await self._handler.sorry(update)
            except Exception as failed:
                log.warning("pemilik tidak bisa diberi tahu: %s", type(failed).__name__)
        await self._save_offset(update_id + 1)

    async def _save_offset(self, offset: int | None) -> None:
        await run_db(self._sf, lambda s: set_state(s, f"tg_offset:{_bot_id(self._token)}", offset))
        self._offset = offset

    async def _connect(self, token: str) -> None:
        bot_id = _bot_id(token)

        def load(s):
            offset = get_state(s, f"tg_offset:{bot_id}")
            if get_state(s, "tg_bot") != bot_id:
                drafts.clear(s)   # nomor pesan dihitung per bot: draf bot lama bisa bentrok dengan pesan di bot ini
                set_state(s, "tg_bot", bot_id)
            return offset
        self._offset = await run_db(self._sf, load)
        self._token = token
        self._tg = Telegram(token, self._http)
        self._handler = self._make_handler(self._sf, self._tg)
        self._pause = 1
        self._set("connecting")
        self._reader = asyncio.create_task(self._read_loop(self._handler))

    async def _disconnect(self) -> None:
        if self._reader is not None:
            self._reader.cancel()
            await asyncio.gather(self._reader, return_exceptions=True)
        if self._tg is not None:
            await self._tg.aclose()
        self._reader = self._tg = self._handler = None
        self._token = ""

    async def _read_loop(self, handler: Handler) -> None:
        """Membaca gambar terpisah dari tombol dan pesan, karena AI bisa butuh puluhan detik."""
        pause = 1
        while True:
            handler.wake.clear()
            try:
                await handler.process_reading()
            except Exception as e:
                if isinstance(e, TelegramError):
                    log.warning("baca gambar tertunda: %s", e)
                else:
                    log.exception("baca gambar tertunda")
                await self._sleep(pause)
                pause = min(pause * 2, MAX_PAUSE_S)
            else:
                pause = 1
                await handler.wake.wait()

    async def _cleanup(self) -> None:
        if time.monotonic() - self._cleaned >= CLEANUP_S:
            await run_db(self._sf, lambda s: drafts.cleanup(s, int(time.time())))
            self._cleaned = time.monotonic()

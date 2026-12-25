"""Menjawab pemilik di Telegram: gambar menjadi kartu, ketikan menjadi kartu, tombol mengubah kartu.

Update yang sama boleh diproses ulang (app mati atau jaringan putus di tengah jalan) tanpa membuat draf atau
transaksi kedua. Sesi database selalu ditutup sebelum menunggu Telegram atau AI."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time

from cashflow import drafts
from cashflow.ai import connections, images, receipt
from cashflow.bot import cards, text_input
from cashflow.bot.telegram import TelegramError
from cashflow.db import DB_DOWN
from cashflow.models import Draft
from cashflow.settings_store import AppSettings, load_settings

log = logging.getLogger(__name__)

READING = "Membaca struk…"
MANUAL = f"Bisa juga diketik, contohnya:\n{text_input.EXAMPLES}"
HELP = ("Kirim foto struk, bukti transfer, atau slip gaji (gambar atau PDF). "
        f"Struk yang panjang lebih jelas bila dikirim sebagai file.\n\n{MANUAL}")
NOT_UNDERSTOOD = f"Format tidak dikenali. Contoh:\n{text_input.EXAMPLES}"
EXPIRED = "Kartu ini sudah tidak berlaku"
_BUTTON = re.compile(r"d:([0-9]{1,10}):(?:(save|edit|cancel|back)|type:(in|out)|f:(time|description|amount|deduction))")
BAD_TOKEN = (401, 404)   # 404: bentuk tokennya salah; gambarnya dibaca setelah token diperbaiki
MAX_TRIES = 5   # percobaan mengambil satu gambar
MAX_CRASHES = 2   # app mati saat membuka gambar yang sama, misalnya kehabisan memori
CRASHED = "Gambar ini tidak bisa dibuka. Potong bagian struknya saja, lalu kirim sebagai foto."
SKIPPED = "Gagal diproses. Cek dulu kartunya atau menu Transaksi di web, lalu coba lagi."


class Handler:
    def __init__(self, session_factory, telegram, read=connections.read_active, now=lambda: int(time.time())):
        self._sf = session_factory
        self._tg = telegram
        self._read = read
        self._now = now
        self._tries: dict[int, int] = {}
        self.wake = asyncio.Event()   # ada gambar baru untuk process_reading

    def _settings(self) -> AppSettings:
        with self._sf() as s:
            return load_settings(s)

    # ---- pesan dan tombol ----------------------------------------------------------------
    async def handle(self, update: dict) -> None:
        query, message = update.get("callback_query"), update.get("message")
        source = query.get("message") if query else message
        sender = (query or message or {}).get("from") or {}
        chat = (source or {}).get("chat") or {}
        if chat.get("type") != "private" or chat.get("id") != sender.get("id"):
            return
        owner = self._settings().telegram_chat_id
        if not owner:
            if message and str(message.get("text") or "").split()[:1] == ["/start"]:
                await self._tg.send(chat["id"], f"Chat ID Anda: {chat['id']}\nIsi angka ini di menu Setting, bagian Telegram.")
            return
        if str(chat["id"]) != owner:
            return
        if query:
            await self._button(chat["id"], query, source["message_id"])
        elif message.get("photo") or message.get("document"):
            await self._image(chat["id"], message)
        elif "text" in message:
            await self._typed(chat["id"], message)
        else:
            await self._tg.send(chat["id"], HELP)

    async def sorry(self, update: dict) -> None:
        """Beri tahu pemilik bahwa pesan atau tombolnya dilewati karena error."""
        query = update.get("callback_query")
        sender = ((query or update.get("message") or {}).get("from") or {}).get("id")
        if sender is None or str(sender) != self._settings().telegram_chat_id:
            return
        if query:
            await self._tg.answer(query["id"], SKIPPED)
        else:
            await self._tg.send(sender, SKIPPED)

    async def _image(self, chat_id: int, message: dict) -> None:
        file = message.get("document") or max(message["photo"], key=lambda p: p["width"] * p["height"])
        if (file.get("file_size") or 0) > images.MAX_BYTES:
            await self._tg.send(chat_id, images.TOO_BIG_FILE)
            return
        with self._sf() as s:
            known = drafts.for_message(s, chat_id, message["message_id"])
        if known is None:
            card = await self._tg.send(chat_id, READING)   # dulu, supaya pembaca gambar selalu punya pesan untuk diganti
            with self._sf() as s:
                drafts.new_reading(s, chat_id, message["message_id"], file["file_id"], message.get("caption"),
                                   message["date"], card)
        self.wake.set()

    async def _typed(self, chat_id: int, message: dict) -> None:
        text = message["text"]
        with self._sf() as s:
            edited = drafts.edited_by(s, chat_id, message["message_id"])
        if edited is not None:
            await self._show(edited.id)
            return
        tx = text_input.parse(text, message["date"])
        if tx is None and not text.startswith("/"):
            with self._sf() as s:
                d = drafts.editing(s, chat_id)
                error = None
                if d is not None:
                    try:
                        drafts.apply_edit(s, d, text, message["date"], message["message_id"])
                    except ValueError as e:
                        error = str(e)
            if d is not None:
                if error:
                    await self._tg.send(chat_id, f"{error}\n\nKetik lagi, atau tekan Kembali di kartunya.")
                else:
                    await self._show(d.id)
                return
        if tx is None:
            await self._tg.send(chat_id, HELP if text.startswith("/") else NOT_UNDERSTOOD)
            return
        await self._end_edit(chat_id)   # transaksi baru, bukan isian untuk kartu yang sedang diubah
        with self._sf() as s:
            d = (drafts.new_open(s, chat_id, message["message_id"], tx, message["date"])
                 or drafts.for_message(s, chat_id, message["message_id"]))
        if d.card_message_id is None:
            await self._show(d.id)

    async def _button(self, chat_id: int, query: dict, message_id: int) -> None:
        m = _BUTTON.fullmatch(query.get("data") or "")
        draft_id = int(m[1]) if m else 0
        with self._sf() as s:
            d = s.get(Draft, draft_id)
            if d is None or d.chat_id != chat_id or d.status in ("reading", "failed"):
                d = None
            elif d.card_message_id != message_id:
                d.card_message_id = message_id
                s.commit()
        await self._end_edit(chat_id, except_id=draft_id)
        if d is None:
            await self._tg.answer(query["id"], EXPIRED)
            return
        _, action, tx_type, field = m.groups()
        toast, view = "", "card"
        with self._sf() as s:
            if action == "save":
                toast = "Tersimpan" if drafts.save(s, draft_id, self._now()) else ""
            elif action == "cancel":
                drafts.cancel(s, draft_id)
            elif tx_type:
                drafts.set_type(s, draft_id, tx_type)
            elif field:
                drafts.start_edit(s, draft_id, field)
                view = "prompt"
            elif action == "edit":
                view = "menu"
        await self._show(draft_id, view)
        await self._tg.answer(query["id"], toast)

    async def _end_edit(self, chat_id: int, except_id: int | None = None) -> None:
        """Berhenti menunggu ketikan; kartu yang tadinya menunggu dikembalikan ke tampilan biasa."""
        with self._sf() as s:
            d = drafts.editing(s, chat_id)
            drafts.stop_edit(s, chat_id)
        if d is not None and d.id != except_id:
            await self._show(d.id)

    # ---- kartu ---------------------------------------------------------------------------
    def _set_card(self, draft_id: int, message_id: int) -> None:
        with self._sf() as s:
            s.get(Draft, draft_id).card_message_id = message_id
            s.commit()

    async def _show(self, draft_id: int, view: str = "card") -> None:
        """Tampilkan keadaan draf sekarang. Draf yang sudah selesai selalu tampil sebagai kartu akhir."""
        with self._sf() as s:
            d = s.get(Draft, draft_id)
            if d is None:
                return
            if d.status == "failed":
                text, buttons = d.problem, []
            elif d.status == "open" and view == "menu":
                text, buttons = cards.render_menu(d)
            elif d.status == "open" and view == "prompt" and d.editing:
                text, buttons = cards.render_prompt(d)
            else:
                text, buttons = cards.render(d, drafts.warnings(s, d), drafts.problems(d))
            chat_id, card, pre = d.chat_id, d.card_message_id, d.status != "failed"
        await self._replace(draft_id, chat_id, card, text, buttons, pre)

    async def _replace(self, draft_id: int, chat_id: int, card: int | None, text: str, buttons, pre: bool) -> None:
        if card is not None:
            try:
                return await self._tg.edit(chat_id, card, text, buttons, pre=pre)
            except TelegramError as e:
                if e.status != 400:
                    raise
                # pesan lamanya sudah dihapus atau tidak bisa diubah lagi: kirim yang baru
        self._set_card(draft_id, await self._tg.send(chat_id, text, buttons, pre=pre))

    # ---- membaca gambar ------------------------------------------------------------------
    async def process_reading(self) -> None:
        """Baca semua gambar yang menunggu, satu per satu, dan tampilkan hasilnya. Error sementara diteruskan ke
        pemanggil untuk dicoba lagi; yang belum dibaca atau belum tampil tetap tercatat di database."""
        while True:
            with self._sf() as s:
                done, d = drafts.next_undelivered(s), drafts.next_reading(s)
            if done is not None:
                await self._deliver(done.id)
            elif d is not None:
                problem = await self._read_one(d)
                self._tries.pop(d.id, None)
                if problem:
                    with self._sf() as s:
                        drafts.fail(s, s.get(Draft, d.id), problem)
            else:
                return

    async def _deliver(self, draft_id: int) -> None:
        try:
            await self._show(draft_id)
        except TelegramError as e:
            if e.transient or e.status in BAD_TOKEN:
                raise
            log.warning("kartu tidak bisa dikirim: %s", e)
        with self._sf() as s:
            s.get(Draft, draft_id).undelivered = False
            s.commit()

    async def _read_one(self, d: Draft) -> str | None:
        """None bila berhasil; selain itu penjelasan untuk pemilik."""
        try:
            data = await self._tg.download(d.file_id)
            with self._sf() as s:
                if drafts.opening(s, d.id) > MAX_CRASHES:
                    return CRASHED
            try:
                parts = await asyncio.to_thread(images.prepare, data)
            finally:
                try:
                    with self._sf() as s:
                        drafts.opened(s, d.id)
                except Exception:   # jangan menutupi pembatalan saat app berhenti; sisa hitungan 1 tidak berbahaya
                    log.exception("hitungan percobaan gambar tidak tersimpan")
            source_hash = hashlib.sha256(data).hexdigest()
            r = await self._read(self._sf, parts, d.created_ts, source_hash)
            with self._sf() as s:
                drafts.fill(s, s.get(Draft, d.id), r, source_hash)
            return None
        except images.Unsupported as e:
            return str(e)
        except receipt.NotConfigured as e:
            return f"{e} Setelah itu kirim ulang gambarnya.\n\n{MANUAL}"
        except receipt.ReadFailed as e:
            log.warning("struk gagal dibaca: %s", e)
            return f"Struk gagal dibaca ({e}). Coba kirim ulang.\n\n{MANUAL}"
        except TelegramError as e:
            if e.status >= 500:   # bisa jadi hanya file ini: jangan menahan gambar lain selamanya
                self._tries[d.id] = self._tries.get(d.id, 0) + 1
            if e.status in BAD_TOKEN or (e.transient and self._tries.get(d.id, 0) < MAX_TRIES):
                raise
            log.warning("gambar tidak bisa diambil: %s", e)
            return "Gambarnya tidak bisa diambil dari Telegram. Coba kirim ulang."
        except DB_DOWN:
            raise
        except Exception:
            log.exception("gagal memproses gambar")
            return f"Terjadi kesalahan saat membaca gambar ini. Coba kirim ulang.\n\n{MANUAL}"

"""Menjawab pemilik di Telegram: gambar menjadi kartu, ketikan menjadi kartu, tombol mengubah kartu.

Update yang sama boleh diproses ulang (app mati atau jaringan putus di tengah jalan) tanpa membuat draf atau
transaksi kedua. Sesi database selalu ditutup sebelum menunggu Telegram atau AI."""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from weakref import WeakValueDictionary

from cashflow import categories, drafts
from cashflow.ai import connections, images, receipt
from cashflow.bot import cards, text_input
from cashflow.bot.telegram import TelegramError
from cashflow.db import DB_DOWN, run_db
from cashflow.models import Draft
from cashflow.settings_store import AppSettings, load_settings

log = logging.getLogger(__name__)

READING = "Membaca struk…"
MANUAL = f"Bisa juga diketik. Contoh:\n{text_input.EXAMPLES}"
HELP = ("Kirim foto struk, bukti transfer, atau slip gaji (gambar atau PDF). "
        f"Struk yang panjang lebih jelas bila dikirim sebagai file.\n\n{MANUAL}")
NOT_UNDERSTOOD = f"Format tidak dikenali. Contoh:\n{text_input.EXAMPLES}"
EXPIRED = "Kartu ini sudah tidak berlaku"
_BUTTON = re.compile(r"d:([0-9]{1,10}):(?:(save|edit|cancel|back)|type:(in|out)|f:(time|description|amount|deduction)|cat:([0-9]{1,9}))")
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
        self._cards: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()
        self.wake = asyncio.Event()   # ada gambar baru untuk process_reading

    async def _db(self, fn):
        return await run_db(self._sf, fn)

    async def _settings(self) -> AppSettings:
        return await self._db(load_settings)

    # ---- pesan dan tombol ----------------------------------------------------------------
    async def handle(self, update: dict) -> None:
        query, message = update.get("callback_query"), update.get("message")
        source = query.get("message") if query else message
        sender = (query or message or {}).get("from") or {}
        chat = (source or {}).get("chat") or {}
        if chat.get("type") != "private" or chat.get("id") != sender.get("id"):
            return
        owner = (await self._settings()).telegram_chat_id
        if not owner:
            if message and str(message.get("text") or "").split()[:1] == ["/start"]:
                await self._tg.send(chat["id"], f"Chat ID Anda: <code>{chat['id']}</code>\n\nIsi angka ini di menu Setting, bagian Telegram.", html=True)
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
            await self._tg.send(chat["id"], cards.with_examples(HELP), html=True)

    async def sorry(self, update: dict) -> None:
        """Beri tahu pemilik bahwa pesan atau tombolnya dilewati karena error."""
        query = update.get("callback_query")
        sender = ((query or update.get("message") or {}).get("from") or {}).get("id")
        if sender is None or str(sender) != (await self._settings()).telegram_chat_id:
            return
        await self._redraw(sender, update)
        if query:
            await self._tg.answer(query["id"], SKIPPED)
        else:
            await self._tg.send(sender, SKIPPED)

    async def _redraw(self, chat_id: int, update: dict) -> None:
        """Draf dari pesan yang dilewati mungkin sudah berubah tanpa kartunya ikut berubah: tampilkan lagi nanti."""
        query, message = update.get("callback_query"), update.get("message") or {}

        def mark(s):
            if query:
                m = _BUTTON.fullmatch(query.get("data") or "")
                d = s.get(Draft, int(m[1])) if m else None
            else:
                d = drafts.edited_by(s, chat_id, message.get("message_id")) or drafts.for_message(s, chat_id, message.get("message_id"))
            if d is not None and d.chat_id == chat_id:
                drafts.redraw(s, d.id)
        await self._db(mark)
        self.wake.set()

    async def _image(self, chat_id: int, message: dict) -> None:
        file = message.get("document") or max(message["photo"], key=lambda p: p["width"] * p["height"])
        if (file.get("file_size") or 0) > images.MAX_BYTES:
            await self._tg.send(chat_id, images.TOO_BIG_FILE)
            return
        known = await self._db(lambda s: drafts.for_message(s, chat_id, message["message_id"]))
        if known is None:
            card = await self._tg.send(chat_id, READING)   # dulu, supaya pembaca gambar selalu punya pesan untuk diganti
            await self._db(lambda s: drafts.new_reading(s, chat_id, message["message_id"], file["file_id"],
                                                        message.get("caption"), message["date"], card))
        self.wake.set()

    async def _typed(self, chat_id: int, message: dict) -> None:
        text = message["text"]
        edited = await self._db(lambda s: drafts.edited_by(s, chat_id, message["message_id"]))
        if edited is not None:
            await self._show(edited.id)
            return
        tx = text_input.parse(text, message["date"])
        if tx is None and not text.startswith("/"):
            def edit(s):
                d = drafts.editing(s, chat_id)
                if d is not None:
                    try:
                        drafts.apply_edit(s, d, text, message["date"], message["message_id"])
                    except ValueError as e:
                        return d, str(e)
                return d, None
            d, error = await self._db(edit)
            if d is not None:
                if error:
                    await self._tg.send(chat_id, f"{error}\n\nKetik lagi, atau tekan Kembali di kartunya.")
                else:
                    await self._show(d.id)
                return
        if tx is None:
            await self._tg.send(chat_id, cards.with_examples(HELP if text.startswith("/") else NOT_UNDERSTOOD), html=True)
            return
        await self._end_edit(chat_id)   # transaksi baru, bukan isian untuk kartu yang sedang diubah
        d = await self._db(lambda s: drafts.new_open(s, chat_id, message["message_id"], tx, message["date"])
                           or drafts.for_message(s, chat_id, message["message_id"]))
        if d.card_message_id is None:
            await self._show(d.id)

    async def _button(self, chat_id: int, query: dict, message_id: int) -> None:
        m = _BUTTON.fullmatch(query.get("data") or "")
        draft_id = int(m[1]) if m else 0

        def find(s) -> bool:
            d = s.get(Draft, draft_id)
            if d is None or d.chat_id != chat_id or d.status in ("reading", "failed"):
                return False
            if d.card_message_id != message_id:
                d.card_message_id = message_id
                s.commit()
            return True
        found = await self._db(find)
        await self._end_edit(chat_id, except_id=draft_id)
        if not found:
            await self._tg.answer(query["id"], EXPIRED)
            return
        _, action, tx_type, field, category_id = m.groups()

        def act(s) -> str:
            if action == "save":
                if drafts.save(s, draft_id, self._now()):
                    return "Tersimpan"
                d = s.get(Draft, draft_id)   # kartu lama bisa punya tombol Simpan walau isiannya belum lengkap
                return drafts.problems(s, d)[0] if d.status == "open" else ""
            if action == "cancel":
                drafts.cancel(s, draft_id)
            elif tx_type:
                drafts.set_type(s, draft_id, tx_type)
            elif category_id:
                drafts.set_category(s, draft_id, int(category_id))
            elif field:
                drafts.start_edit(s, draft_id, field)
            return ""
        toast = await self._db(act)
        await self._show(draft_id, "prompt" if field else "menu" if action == "edit" else "card")
        await self._tg.answer(query["id"], toast)

    async def _end_edit(self, chat_id: int, except_id: int | None = None) -> None:
        """Berhenti menunggu ketikan; kartu yang tadinya menunggu dikembalikan ke tampilan biasa."""
        def stop(s):
            d = drafts.editing(s, chat_id)
            drafts.stop_edit(s, chat_id)
            return d
        d = await self._db(stop)
        if d is None or d.id == except_id:
            return
        try:
            await self._show(d.id)
        except TelegramError as e:
            if e.status in BAD_TOKEN or not e.transient:
                raise
            await self._db(lambda s: drafts.redraw(s, d.id))   # perintah pemilik tidak perlu menunggu kartu lain
            self.wake.set()

    # ---- kartu ---------------------------------------------------------------------------
    async def _set_card(self, draft_id: int, message_id: int) -> None:
        def save(s):
            s.get(Draft, draft_id).card_message_id = message_id
            s.commit()
        await self._db(save)

    async def _show(self, draft_id: int, view: str = "card", behind_only: bool = False) -> None:
        """Tampilkan keadaan draf sekarang. Draf yang sudah selesai selalu tampil sebagai kartu akhir.
        Satu kartu dikirim bergantian: isi lama dari pembaca gambar tidak boleh tiba setelah isi baru dari tombol."""
        lock = self._cards.setdefault(draft_id, asyncio.Lock())
        async with lock:
            await self._show_now(draft_id, view, behind_only)

    async def _show_now(self, draft_id: int, view: str, behind_only: bool) -> None:
        def render(s):
            d = s.get(Draft, draft_id)
            if d is None or (behind_only and not d.undelivered):
                return None
            choices = [(c.id, c.name) for c in categories.active(s)] if d.status == "open" else []
            name = (dict(choices) if d.status == "open" else categories.names(s)).get(d.category_id)
            if d.status == "failed":
                text, buttons = cards.with_examples(d.problem), []
            elif d.status == "open" and view == "menu":
                text, buttons = cards.render_menu(d, name)
            elif d.status == "open" and view == "prompt" and d.editing:
                text, buttons = cards.render_prompt(d, name)
            else:
                text, buttons = cards.render(d, drafts.warnings(s, d), drafts.problems(s, d), choices, name)
            return d.chat_id, d.card_message_id, text, buttons
        shown = await self._db(render)
        if shown is not None:
            await self._replace(draft_id, *shown)
            await self._delivered(draft_id)

    async def _delivered(self, draft_id: int) -> None:
        await self._db(lambda s: drafts.delivered(s, draft_id))

    async def _replace(self, draft_id: int, chat_id: int, card: int | None, text: str, buttons) -> None:
        if card is not None:
            try:
                return await self._tg.edit(chat_id, card, text, buttons, html=True)
            except TelegramError as e:
                if e.status != 400:
                    raise
                # pesan lamanya sudah dihapus atau tidak bisa diubah lagi: kirim yang baru
        await self._set_card(draft_id, await self._tg.send(chat_id, text, buttons, html=True))

    # ---- membaca gambar ------------------------------------------------------------------
    async def process_reading(self) -> None:
        """Baca semua gambar yang menunggu, satu per satu, dan tampilkan hasilnya. Error sementara diteruskan ke
        pemanggil untuk dicoba lagi; yang belum dibaca atau belum tampil tetap tercatat di database."""
        failed: dict[int, TelegramError] = {}   # kartu yang ditolak server: yang lain jalan dulu
        while True:
            done, d = await self._db(lambda s: (drafts.next_undelivered(s, set(failed)), drafts.next_reading(s)))
            if done is not None:
                try:
                    await self._deliver(done.id)
                except TelegramError as e:
                    if e.status < 500:
                        raise
                    failed[done.id] = e
            elif d is not None:
                problem = await self._read_one(d)
                self._tries.pop(d.id, None)
                if problem:
                    await self._db(lambda s: drafts.fail(s, s.get(Draft, d.id), problem))
            elif failed:
                raise next(iter(failed.values()))
            else:
                return

    async def _deliver(self, draft_id: int) -> None:
        try:
            await self._show(draft_id, "prompt", behind_only=True)   # kartu biasa bila tidak sedang diubah
        except TelegramError as e:
            if e.transient or e.status in BAD_TOKEN:
                raise
            log.warning("kartu tidak bisa dikirim: %s", e)
            await self._delivered(draft_id)

    async def _read_one(self, d: Draft) -> str | None:
        """None bila berhasil; selain itu penjelasan untuk pemilik."""
        try:
            data = await self._tg.download(d.file_id)
            if await self._db(lambda s: drafts.opening(s, d.id)) > MAX_CRASHES:
                return CRASHED
            try:
                parts = await asyncio.to_thread(images.prepare, data)
            finally:
                try:
                    await self._db(lambda s: drafts.opened(s, d.id))
                except Exception:   # jangan menutupi pembatalan saat app berhenti; sisa hitungan 1 tidak berbahaya
                    log.exception("hitungan percobaan gambar tidak tersimpan")
            source_hash = hashlib.sha256(data).hexdigest()
            r = await self._read(self._sf, parts, d.created_ts, source_hash)
            await self._db(lambda s: drafts.fill(s, s.get(Draft, d.id), r, source_hash))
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

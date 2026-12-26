"""Kabar langsung ke browser lewat WebSocket. Isinya hanya tanda ("transaksi berubah") dan progress; datanya tetap
diambil halaman lewat API yang memeriksa login."""
from __future__ import annotations

import asyncio
import re
import time

from sqlalchemy import event

from cashflow.models import AIUsage, Category, Transaction

_WATCHED = (Transaction, AIUsage, Category)   # yang tampil di halaman

QUEUE = 100
RESYNC = {"type": "resync", "data": None}   # ada kabar yang terlewat: halaman memuat ulang datanya
_ID = re.compile(r"[0-9a-f]{16,64}")
_EVERY_S = 0.1


class Hub:
    """publish boleh dipanggil dari thread mana pun."""

    def __init__(self):
        self._subs: dict[asyncio.Queue, asyncio.AbstractEventLoop] = {}

    def subscribe(self) -> asyncio.Queue:
        queue = asyncio.Queue(QUEUE)
        self._subs = {**self._subs, queue: asyncio.get_running_loop()}   # diganti, bukan diubah: aman dibaca thread lain
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subs = {q: loop for q, loop in self._subs.items() if q is not queue}

    def publish(self, kind: str, data=None) -> None:
        message = {"type": kind, "data": data}
        for queue, loop in self._subs.items():
            try:
                loop.call_soon_threadsafe(_put, queue, message)
            except RuntimeError:   # app sedang berhenti
                pass


def _put(queue: asyncio.Queue, message: dict) -> None:
    if queue.full():   # browser terlalu lambat: jangan menumpuk di memori
        while not queue.empty():
            queue.get_nowait()
        message = RESYNC
    queue.put_nowait(message)


class Progress:
    """progress(teks, selesai, jumlah) untuk satu pekerjaan; tanpa nomor yang sah tidak mengirim apa pun."""

    def __init__(self, hub: Hub, job: str | None):
        self._hub = hub
        self._job = job if job and _ID.fullmatch(job) else None
        self._text, self._at = None, 0.0

    def __call__(self, text: str, done: int | None = None, total: int | None = None) -> None:
        now = time.monotonic()
        if self._job is None or (text == self._text and done != total and now - self._at < _EVERY_S):
            return
        self._text, self._at = text, now
        self._hub.publish("progress", {"id": self._job, "text": text, "done": done, "total": total})


def watch(session_factory, hub: Hub, after=None) -> None:
    """Setiap transaksi, kategori, dan pemakaian AI yang tersimpan, dari web, bot, atau impor, dikabarkan setelah commit: ke browser,
    dan lewat after() bila diisi."""
    def flushed(session, _):
        if any(isinstance(o, _WATCHED) for group in (session.new, session.dirty, session.deleted) for o in group):
            session.info["tx_changed"] = True

    def executed(state):
        if (state.is_insert or state.is_update or state.is_delete) and state.bind_mapper is Transaction.__mapper__:
            state.session.info["tx_changed"] = True

    def committed(session):
        if session.info.pop("tx_changed", False):
            hub.publish("transactions")
            if after:
                after()

    def rolled_back(session):
        session.info.pop("tx_changed", None)

    for name, fn in (("after_flush", flushed), ("do_orm_execute", executed), ("after_commit", committed),
                     ("after_rollback", rolled_back)):
        event.listen(session_factory, name, fn)

"""Backup ke Google Sheets di dalam proses web: kapan menyinkronkan, urutannya, dan percobaan ulangnya. Transaksi
tidak pernah menunggu Google. Isi file kunci dan transaksi tidak masuk log."""
from __future__ import annotations

import asyncio
import logging
import time
import traceback
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import select

from cashflow import categories
from cashflow.bot.telegram import Telegram
from cashflow.db import run_db
from cashflow.importer import plain
from cashflow.models import Transaction
from cashflow.settings_store import load_settings
from cashflow.sheets import config
from cashflow.sheets.google import Sheets, SheetsError
from cashflow.sheets.layout import (Book, Diff, LayoutProblem, Row, check, compare, fingerprint, needs_approval,
                                    requests, stale_months, to_rows)
from cashflow.timeutil import fmt_wib, wib_datetime

log = logging.getLogger(__name__)

QUIET_S = 10          # perubahan beruntun digabung
MAX_WAIT_S = 60
RETRY_S, MAX_RETRY_S = 60, 3600
CHECK_S = 3600        # memeriksa apakah pemilik perlu dikabari
TELL_AFTER_S = 86400
_ALL_YEARS = 0
STOP_WAIT_S = 5       # tulisan yang sudah dikirim ditunggu sebentar saat app berhenti
_NO_KEY = "File kunci yang tersimpan tidak bisa dibuka. Unggah ulang file kunci."
_UNKNOWN = "Terjadi kesalahan saat menyinkronkan. Rinciannya di log."
_COLUMNS = (Transaction.id, Transaction.tx_type, Transaction.occurred_ts, Transaction.description, Transaction.amount,
            Transaction.deduction, Transaction.deduction_note, Transaction.category_id, Transaction.created_ts, Transaction.updated_ts)


@dataclass
class _Job:
    year: int
    sheet_id: str
    state: config.YearState
    rows: list[Row]             # transaksi tahun ini saat putaran dimulai
    book: Book | None = None
    diff: Diff | None = None


def _all_rows(s) -> list[Row]:
    return to_rows(s.execute(select(*_COLUMNS)).all(), categories.names(s))


def _of(rows: list[Row], year: int) -> list[Row]:
    return [r for r in rows if r.year == year]


def _in_sync(st: config.YearState, sheet_id: str, rows: list[Row]) -> bool:
    return st.sheet_id == sheet_id and st.synced == fingerprint(rows)


def _where(e: Exception) -> str:
    """Jenis dan tempat kesalahan. Pesannya tidak ikut, karena bisa memuat isi transaksi."""
    frames = traceback.extract_tb(e.__traceback__)
    return f"{type(e).__name__} di {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else type(e).__name__


def overview(s, now: int) -> list[dict]:
    """Keadaan tiap tahun untuk halaman Setting, terbaru di atas."""
    cfg, rows = config.load(s), _all_rows(s)
    out = []
    for year in sorted({wib_datetime(now).year, *cfg.links, *(r.year for r in rows)}, reverse=True):
        st, mine, link = config.load_state(s, year), _of(rows, year), cfg.links.get(year)
        state = ("no_link" if not link else "blocked" if st.missing else "error" if st.problem
                 else "ok" if _in_sync(st, link, mine) else "pending")
        last = {"at": f"{wib_datetime(st.ok_ts):%Y-%m-%dT%H:%M}", "how": st.how, "count": st.count} if st.ok_ts else None
        out.append({"year": year, "link": config.link_url(link) if link else "", "count": len(mine), "state": state,
                    "message": st.problem if link else "", "missing": st.missing if link else 0, "last": last})
    return out


class SheetSync:
    on_change = None   # dipanggil tanpa argumen setiap status berubah

    def __init__(self, session_factory, make_client=Sheets, make_telegram=Telegram, clock=time.time, mono=time.monotonic):
        self._sf = session_factory
        self._make_client, self._make_telegram = make_client, make_telegram
        self._clock, self._mono = clock, mono
        self._loop: asyncio.AbstractEventLoop | None = None
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()
        self._busy = False
        self._written = asyncio.Event()                         # tidak ada tulisan yang sedang dikirim
        self._written.set()
        self._manual: dict[int, int] | None = None              # tombol ditekan: tahun -> jumlah yang disetujui hilang
        self._only: set[int] | None = None                      # tahun yang diminta tombol; None berarti semua
        self._first: float | None = None                        # perubahan pertama yang belum disinkronkan
        self._last = 0.0
        self._retry: dict[int, float] = {}
        self._pauses: dict[int, int] = {}
        self._check_at = 0.0

    @property
    def running(self) -> bool:
        return self._busy or self._manual is not None

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._retry[_ALL_YEARS] = self._mono()   # perubahan yang belum terkirim saat app mati
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self._loop = None
        if self._task is not None:
            try:
                await asyncio.wait_for(self._written.wait(), STOP_WAIT_S)
            except TimeoutError:
                pass
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    def changed(self) -> None:
        """Boleh dipanggil dari thread mana pun."""
        loop = self._loop
        if loop is not None:
            try:
                loop.call_soon_threadsafe(self._mark)
            except RuntimeError:   # app sedang berhenti
                pass

    def _mark(self) -> None:
        self._last = self._mono()
        if self._first is None:
            self._first = self._last
        self._wake.set()

    def request(self, approve: dict[int, int], years: set[int] | None = None) -> None:
        """Tombol Sinkronkan sekarang (semua tahun), atau tombol di satu tahun. Dipanggil dari event loop."""
        if self._manual is None:
            self._only = years
        elif self._only is not None:
            self._only = None if years is None else self._only | years
        self._manual = {**(self._manual or {}), **approve}
        self._wake.set()

    def _announce(self) -> None:
        if self.on_change:
            self.on_change()

    # ---- kapan ---------------------------------------------------------------------
    async def _run(self) -> None:
        while True:
            self._wake.clear()
            delay = await self._step()
            if delay > 0:
                try:
                    await asyncio.wait_for(self._wake.wait(), delay)
                except TimeoutError:
                    pass

    async def _step(self) -> float:
        """Mengerjakan yang sudah waktunya, lalu memberi tahu berapa detik sampai yang berikutnya."""
        now = self._mono()
        due = {y for y, at in self._retry.items() if at <= now}
        try:
            if self._manual is not None:
                approve, only, self._busy, self._manual = self._manual, self._only, True, None
                if only is None:   # perubahan di tahun lain tetap menunggu gilirannya
                    self._first = None
                await self.sync("manual", approve, only)
            elif self._first is not None and (now - self._last >= QUIET_S or now - self._first >= MAX_WAIT_S):
                self._first = None
                await self.sync("auto")
            elif due:
                await self.sync("auto", only=None if _ALL_YEARS in due else due)
            elif now >= self._check_at:
                await self._tell()
        except Exception as e:   # database putus, atau kesalahan di kode ini: dicoba lagi
            log.error("sinkron Google Sheets gagal: %s", _where(e))
            self._later(_ALL_YEARS)
        if now >= self._check_at:
            self._check_at = now + CHECK_S
        return self._next()

    def _next(self) -> float:
        if self._manual is not None:
            return 0
        times = [self._check_at, *self._retry.values()]
        if self._first is not None:
            times.append(min(self._last + QUIET_S, self._first + MAX_WAIT_S))
        return max(0.0, min(times) - self._mono())

    def _later(self, year: int, at_least: int = 0) -> None:
        pause = self._pauses.get(year, RETRY_S)
        self._retry[year] = self._mono() + max(pause, at_least)
        self._pauses[year] = min(pause * 2, MAX_RETRY_S)

    # ---- satu putaran --------------------------------------------------------------
    async def sync(self, how: str, approve: dict[int, int] | None = None, only: set[int] | None = None) -> None:
        for year in list(self._retry) if only is None else only:
            self._retry.pop(year, None)
        self._busy = True
        self._announce()
        try:
            auto = await self._sync(how, approve or {}, only)
            self._pauses.pop(_ALL_YEARS, None)
        finally:
            self._busy = False
            self._announce()
        if auto:
            await self._tell()

    async def _sync(self, how: str, approve: dict[int, int], only: set[int] | None) -> bool:
        def load(s):
            cfg = config.load(s)
            if how == "auto" and not cfg.auto:
                return cfg, [], {}, {}
            names = {str(i): plain(name) for i, name in categories.names(s).items()}
            return cfg, _all_rows(s), {y: config.load_state(s, y) for y in cfg.links}, names
        cfg, rows, states, names = await run_db(self._sf, load)
        jobs = [_Job(y, cfg.links[y], st, _of(rows, y)) for y, st in sorted(states.items()) if only is None or y in only]
        if cfg.key_unreadable:
            for j in jobs:
                await self._save(j, self._broken(j, _NO_KEY))
            return cfg.auto
        for j in jobs:   # disimpan bersama statusnya, supaya masih berlaku bila tulisannya gagal lalu diulang
            if approve.get(j.year, 0) > j.state.approved:   # pemilik mengira sudah beres: masalah berikutnya dikabari lagi
                j.state = replace(j.state, approved=approve[j.year], told=False, since=None)
        if how == "auto":   # tahun yang bermasalah ikut walaupun isinya sudah kembali sama
            jobs = [j for j in jobs if j.state.problem or not _in_sync(j.state, j.sheet_id, j.rows)]
        if not cfg.private_key or not jobs:
            return cfg.auto
        client = self._make_client(cfg.email, cfg.private_key)
        try:
            ready = [j for j in jobs if await self._attempt(j, cfg.auto, self._read(client, j, rows, names))]
            # file tujuan dulu, baru file yang ditinggalkan transaksinya
            for j in sorted(ready, key=lambda j: j.diff.moved_out):
                await self._attempt(j, cfg.auto, self._write(client, j, rows, names, how))
        finally:
            await client.aclose()
        return cfg.auto

    def _broken(self, j: _Job, message: str, missing: int = 0) -> config.YearState:
        return replace(j.state, problem=message, missing=missing, since=j.state.since or int(self._clock()))

    async def _attempt(self, j: _Job, auto: bool, work) -> bool:
        """Masalah di satu file dicatat di tahunnya dan tidak menahan file lain."""
        again = None
        try:
            return await work
        except SheetsError as e:
            message, again = e.message, e.retry_after if e.transient else None
        except LayoutProblem as e:
            message = str(e)
        except Exception as e:
            log.error("sinkron Google Sheets tahun %s gagal: %s", j.year, _where(e))
            message, again = _UNKNOWN, 0
        await self._save(j, self._broken(j, message))
        if auto and again is not None:
            self._later(j.year, again)
        else:
            self._pauses.pop(j.year, None)
        return False

    async def _read(self, client, j: _Job, rows: list[Row], names: dict[str, str]) -> bool:
        j.book = await client.read(j.sheet_id)
        check(j.year, j.book)
        j.diff = compare(j.year, j.book.old, rows, set(names.values()), j.state.names)
        missing = len(j.diff.deleted)
        if needs_approval(j.diff, j.book.old, rows) and missing > j.state.approved:
            self._pauses.pop(j.year, None)
            if j.state.approved:
                j.state = replace(j.state, approved=0, told=False)
            await self._save(j, self._broken(j, f"{missing} transaksi di Sheets sudah tidak ada di app. Sinkron dihentikan "
                                                "supaya bisa Anda periksa dulu.", missing))
            return False
        return True

    async def _write(self, client, j: _Job, rows: list[Row], names: dict[str, str], how: str) -> bool:
        now = int(self._clock())
        months = None if how == "manual" or not j.book.old else stale_months(j.year, j.book.old, rows)
        # selama belum pasti tertulis, tahun ini dianggap belum sama: app bisa mati atau balasannya hilang
        j.state = replace(j.state, synced="")
        await self._save(j, j.state)
        self._written.clear()
        try:
            await client.write(j.sheet_id, requests(j.year, j.book, rows, j.diff, fmt_wib(now), months))
            self._pauses.pop(j.year, None)
            await self._save(j, config.YearState(ok_ts=now, how=how, count=len(j.rows), synced=fingerprint(j.rows),
                                                 sheet_id=j.sheet_id, names=names))
        finally:
            self._written.set()
        return True

    async def _save(self, j: _Job, state: config.YearState) -> None:
        def save(s):
            if config.load(s).links.get(j.year) == j.sheet_id:   # link diganti di tengah jalan: file barunya belum terisi
                config.save_state(s, j.year, state)
        await run_db(self._sf, save)
        self._announce()

    # ---- mengabari pemilik -----------------------------------------------------------
    async def _tell(self) -> None:
        """Satu pesan per masalah, hanya dalam mode otomatis."""
        now = int(self._clock())

        def load(s):
            cfg, st = config.load(s), load_settings(s)
            if not (cfg.auto and (cfg.private_key or cfg.key_unreadable) and cfg.links and st.bot_enabled and st.telegram_bot_token and st.telegram_chat_id):
                return st, []
            news = []
            for year in cfg.links:
                y = config.load_state(s, year)
                if y.problem and not y.told and (y.missing or now - (y.since or now) >= TELL_AFTER_S):
                    news.append((year, cfg.links[year], f"Backup {year} ke Google Sheets bermasalah: {y.problem} Buka Setting untuk memperbaikinya."))
            year = wib_datetime(now).year
            if year not in cfg.links and not config.load_state(s, year).told and _of(_all_rows(s), year):
                news.append((year, None, f"Transaksi {year} belum di-backup karena spreadsheet tahun ini belum ada. "
                                         "Buat spreadsheet baru, bagikan, lalu isi link-nya di Setting."))
            return st, news
        settings, news = await run_db(self._sf, load)
        if not news:
            return
        tg = self._make_telegram(settings.telegram_bot_token)
        try:
            for year, link, text in news:
                await tg.send(int(settings.telegram_chat_id), text)

                def told(s, year=year, link=link):
                    if config.load(s).links.get(year) == link:
                        config.save_state(s, year, replace(config.load_state(s, year), told=True))
                await run_db(self._sf, told)
        except Exception as e:   # sinkronnya sendiri tidak boleh terganggu; dicoba lagi di pemeriksaan berikutnya
            log.warning("pesan backup tidak terkirim: %s", type(e).__name__)
        finally:
            await tg.aclose()

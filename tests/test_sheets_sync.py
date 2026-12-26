import asyncio
from datetime import datetime

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy.exc import OperationalError

from cashflow import categories, ledger
from cashflow.ledger import TxInput
from cashflow.settings_store import save_settings
from cashflow.sheets import config
from cashflow.sheets import sync as sync_module
from cashflow.sheets.google import SheetsError
from cashflow.sheets.layout import ALL, DELETED, EDITED
from cashflow.sheets.sync import SheetSync, overview
from cashflow.timeutil import wib_ts
from cashflow.web.app import create_app
from conftest import NOW
from sheets_fake import FakeBook

A, B, C = "a" * 44, "b" * 44, "c" * 44   # file 2026, 2027, dan pengganti
OFFLINE = ("Google sedang tidak bisa dihubungi.", True)
DENIED = ("Bagikan spreadsheet dulu.", False)
DEC, NOV = wib_ts(datetime(2026, 12, 5, 9)), wib_ts(datetime(2026, 11, 5, 9))
NEXT_YEAR = wib_ts(datetime(2027, 1, 1, 0, 30))
KEY_PEM = rsa.generate_private_key(public_exponent=65537, key_size=2048).private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()


def key_json():
    import json
    return json.dumps({"type": "service_account", "client_email": "x@proyek.iam.gserviceaccount.com", "private_key": KEY_PEM})


class World:
    """Google, Telegram, jam, dan app dalam satu tempat."""

    def __init__(self, sf):
        self.sf, self.books, self.calls, self.fail, self.sent = sf, {A: FakeBook(), B: FakeBook(), C: FakeBook()}, [], {}, []
        self.now, self.lost_reply, self.during_read, self.telegram_down = float(NOW), False, None, False
        self.sync = self.restart()

    def restart(self):
        self.sync = SheetSync(self.sf, make_client=lambda email, key: Client(self), make_telegram=lambda token: Bot(self),
                              clock=lambda: self.now, mono=lambda: self.now)
        return self.sync

    def setup(self, links=None, auto=True, key=True):
        with self.sf() as s:
            config.save(s, {"auto": auto, "links": links or {"2026": link(A)}, **({"key": key_json()} if key else {})})

    def bot(self):
        with self.sf() as s:
            save_settings(s, {"telegram_bot_token": "123456789:" + "A" * 35, "telegram_chat_id": "77", "bot_enabled": True})

    def add(self, desc="Kopi", amount=5000, at=DEC, tx_type="out", category=1):
        with self.sf() as s:
            t = ledger.create(s, TxInput(tx_type, at, desc, amount, category_id=category), int(self.now))
            s.commit()
            return t.id

    def edit(self, tx_id, desc="Kopi", amount=5000, at=DEC, category=1):
        with self.sf() as s:
            ledger.update(s, tx_id, TxInput("out", at, desc, amount, category_id=category), int(self.now))
            s.commit()

    def delete(self, *ids):
        with self.sf() as s:
            for i in ids:
                ledger.delete(s, i)
            s.commit()

    def rename(self, category, name):
        with self.sf() as s:
            categories.change(s, category, name=name)
            s.commit()

    def state(self, year=2026):
        with self.sf() as s:
            return config.load_state(s, year)

    def year(self, year=2026):
        with self.sf() as s:
            return next(y for y in overview(s, int(self.now)) if y["year"] == year)

    def column(self, title, file=A, at=3):
        return [r[at] for r in self.books[file].values(title)[1:]]

    async def step(self, seconds=0):
        self.now += seconds
        return await self.sync._step()

    async def idle(self):
        """Jalankan yang tertunda di awal, lalu lupakan panggilannya."""
        self.sync._retry[0] = self.now
        await self.step()
        self.calls.clear()


class Client:
    def __init__(self, world):
        self.w = world

    def _maybe_fail(self, sheet_id):
        if self.w.fail.get(sheet_id):
            message, transient, *retry = self.w.fail[sheet_id]
            raise SheetsError(message, transient, *retry)

    async def read(self, sheet_id):
        self.w.calls.append(("read", sheet_id))
        self._maybe_fail(sheet_id)
        if self.w.during_read:
            self.w.during_read()
        return self.w.books[sheet_id].read()

    async def write(self, sheet_id, requests):
        self.w.calls.append(("write", sheet_id))
        self.w.books[sheet_id].apply(requests)
        if self.w.lost_reply:
            raise SheetsError(*OFFLINE)

    async def aclose(self):
        self.w.calls.append(("close",))


class Bot:
    def __init__(self, world):
        self.w = world

    async def send(self, chat_id, text):
        if self.w.telegram_down:
            raise RuntimeError("putus")
        self.w.sent.append((chat_id, text))

    async def aclose(self):
        pass


def link(sheet_id):
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit"


@pytest.fixture
def w(session_factory):
    return World(session_factory)


# ---- satu putaran ----------------------------------------------------------------
async def test_add_edit_move_and_delete(w):
    w.setup()
    a, b, c = w.add("Kopi"), w.add("Makan"), w.add("Parkir")
    await w.sync.sync("auto")
    assert w.column(ALL) == ["Kopi", "Makan", "Parkir"] and w.year()["state"] == "ok"
    w.edit(a, "Teh", at=NOV)
    w.delete(b)
    assert w.year()["state"] == "pending"
    await w.sync.sync("auto")
    assert w.column(ALL) == ["Teh", "Parkir"] and w.column(EDITED) == ["Kopi"] and w.column(DELETED) == ["Makan"]
    assert [r[3] for r in w.books[A].values("2026-12")[5:]] == ["Parkir"] and [r[3] for r in w.books[A].values("2026-11")[5:]] == ["Teh"]
    await w.sync.sync("manual")
    assert w.column(EDITED) == ["Kopi"] and w.column(DELETED) == ["Makan"]
    assert w.year()["last"] == {"at": "2026-12-25T13:00", "how": "manual", "count": 2}


async def test_large_import(w):
    w.setup()
    with w.sf() as s:
        ledger.create_many(s, [TxInput("out", DEC + i, f"T{i}", i + 1) for i in range(300)], NOW)
        s.commit()
    await w.sync.sync("auto")
    assert len(w.column(ALL)) == 300 and w.state().count == 300


async def test_lost_reply_never_duplicates(w):
    w.setup()
    a, b = w.add("Kopi"), w.add("Makan")
    await w.sync.sync("auto")
    w.edit(a, "Teh")
    w.delete(b)
    w.lost_reply = True
    await w.sync.sync("auto")
    assert w.year()["state"] == "error"
    w.lost_reply = False
    await w.sync.sync("auto")
    assert w.column(EDITED) == ["Kopi"] and w.column(DELETED) == ["Makan"] and w.year()["state"] == "ok"


async def test_moving_to_another_year(w):
    w.setup({"2026": link(A), "2027": link(B)})
    a = w.add("Kembang api")
    await w.sync.sync("auto")
    w.edit(a, "Kembang api", at=NEXT_YEAR)
    w.calls.clear()
    await w.sync.sync("auto")
    assert [c[1] for c in w.calls if c[0] == "write"] == [B, A]
    assert w.column(ALL, B) == ["Kembang api"] and w.column(ALL) == [] and w.column(EDITED) == ["Kembang api"] and w.column(DELETED) == []


async def test_moving_to_a_year_without_a_file(w):
    w.setup()
    a = w.add()
    w.add("Tetap")
    await w.sync.sync("auto")
    w.edit(a, at=NEXT_YEAR)
    await w.sync.sync("auto")
    assert w.column(ALL) == ["Tetap"] and w.column(EDITED) == ["Kopi"]
    assert (w.year(2027)["state"], w.year(2027)["count"]) == ("no_link", 1)


async def test_one_broken_file_does_not_hold_the_other(w):
    w.setup({"2026": link(A), "2027": link(B)})
    w.add("Lama")
    w.add("Baru", at=NEXT_YEAR)
    w.fail[A] = DENIED
    await w.sync.sync("auto")
    assert w.year()["state"] == "error" and w.year()["message"] == DENIED[0] and w.year(2027)["state"] == "ok"


async def test_unchanged_years_are_not_opened(w):
    w.setup({"2026": link(A), "2027": link(B)})
    w.add()
    await w.sync.sync("auto")
    w.calls.clear()
    await w.sync.sync("auto")
    assert w.calls == []
    w.add("Baru", at=NEXT_YEAR)
    await w.sync.sync("auto")
    assert {c[1] for c in w.calls if len(c) > 1} == {B}


async def test_brake_needs_the_shown_number(w):
    w.setup()
    ids = [w.add(f"T{i}") for i in range(20)]
    await w.sync.sync("auto")
    w.delete(*ids[:11])
    await w.sync.sync("auto")
    assert (w.year()["state"], w.year()["missing"]) == ("blocked", 11) and len(w.column(ALL)) == 20
    w.delete(ids[11])
    await w.sync.sync("manual", {2026: 11})
    assert w.year()["missing"] == 12 and len(w.column(ALL)) == 20 and w.column(DELETED) == []
    await w.sync.sync("manual", {2026: 12})
    assert w.year()["state"] == "ok" and len(w.column(ALL)) == 8 and len(w.column(DELETED)) == 12


async def test_empty_database_never_empties_the_backup(w):
    w.setup()
    a = w.add()
    await w.sync.sync("auto")
    w.delete(a)
    await w.sync.sync("auto")
    assert w.year()["state"] == "blocked" and w.column(ALL) == ["Kopi"]


async def test_change_during_a_sync_stays_pending(w):
    w.setup()
    w.add()

    def later():
        w.during_read = None
        w.add("Susulan")
    w.during_read = later
    await w.sync.sync("auto")
    assert w.column(ALL) == ["Kopi"] and w.year()["state"] == "pending"
    await w.sync.sync("auto")
    assert w.column(ALL) == ["Kopi", "Susulan"]


async def test_link_replaced_during_a_sync(w):
    w.setup()
    w.add()

    def replace_link():
        w.during_read = None
        with w.sf() as s:
            config.save(s, {"links": {"2026": link(C)}})
    w.during_read = replace_link
    await w.sync.sync("auto")
    assert w.year()["state"] == "pending" and w.state().ok_ts is None
    await w.sync.sync("auto")
    assert w.column(ALL, C) == ["Kopi"]


async def test_swapped_file_is_reported(w):
    w.setup({"2027": link(B)})
    w.add(at=NEXT_YEAR)
    await w.sync.sync("auto")
    with w.sf() as s:
        config.save(s, {"links": {"2027": "", "2026": link(B)}})
    w.add()
    await w.sync.sync("auto")
    assert "tertukar" in w.year()["message"] and w.column(ALL, B) == ["Kopi"]


async def test_unexpected_error_hides_its_content(w, caplog):
    w.setup()
    w.add("Rahasia sekali")

    def boom():
        raise KeyError("Rahasia sekali")
    w.during_read = boom
    await w.sync.sync("auto")
    assert w.year()["state"] == "error" and "Rahasia" not in caplog.text + w.year()["message"]


# ---- kategori --------------------------------------------------------------------
async def test_category_change_marks_the_year_pending(w):
    w.setup()
    a = w.add()
    await w.sync.sync("auto")
    w.edit(a, category=2)
    assert w.year()["state"] == "pending"
    await w.sync.sync("auto")
    assert w.column(ALL, at=2) == ["Playing"] and w.column(EDITED, at=2) == ["Living"]
    assert w.books[A].values("2026-12")[5][2] == "Playing"


async def test_rename_updates_the_tabs_but_not_diedit(w):
    w.setup({"2026": link(A), "2027": link(B)})
    for i in range(30):
        w.add(f"T{i}")
    w.add("Baru", at=NEXT_YEAR)
    await w.sync.sync("auto")
    w.rename(1, "a; =b")   # dirapikan di Sheets
    for name in ("a; =b", "Hidup", "hidup"):
        w.rename(1, name)
        await w.sync.sync("auto")
        assert w.books[A].values("2026-12")[5][2] == w.column(ALL, at=2)[0]
        await w.sync.sync("manual")
    assert set(w.column(ALL, at=2)) == {"hidup"} == set(w.column(ALL, B, at=2)) and w.books[A].values("2026-12")[5][2] == "hidup"
    assert w.column(EDITED) == [] == w.column(DELETED) and w.year()["state"] == "ok"


async def test_swapped_names_do_not_fill_diedit(w):
    w.setup()
    for i in range(30):
        w.add(f"T{i}", category=1 + i % 2)
    await w.sync.sync("auto")
    for category, name in ((1, "x"), (2, "Living"), (1, "Playing")):
        w.rename(category, name)
    w.lost_reply = True   # tertulis, tetapi app tidak tahu
    await w.sync.sync("auto")
    w.lost_reply = False
    await w.sync.sync("auto")
    assert w.column(ALL, at=2)[:2] == ["Playing", "Living"] and w.column(EDITED) == [] and w.year()["state"] == "ok"


async def test_filling_an_empty_category_is_not_an_edit(w):
    w.setup()
    a = w.add(category=None)
    await w.sync.sync("auto")
    w.edit(a, category=3)
    await w.sync.sync("auto")
    assert w.column(ALL, at=2) == ["Saving"] and w.column(EDITED) == []
    w.edit(a, amount=6000, category=1)
    await w.sync.sync("auto")
    assert w.column(EDITED, at=4) == [5000]


async def test_old_format_file_is_never_written(w):
    w.setup()
    w.add()
    head = ["Waktu", "Tipe", "Keterangan", "Nilai", "Potongan", "Keterangan potongan", "ID", "Dicatat"]
    w.books[A].add(ALL, [head, ["2026-12-05 09:00:00", "Pengeluaran", "Kopi", 5000, "", "", 1, "2026-12-25 13:00:00"]])
    before = w.books[A].values(ALL)
    for how in ("auto", "manual"):
        await w.sync.sync(how, {2026: 999})
    assert w.books[A].values(ALL) == before and w.books[A].titles() == [ALL] and ("write", A) not in w.calls
    assert w.year()["state"] == "error" and "spreadsheet baru" in w.year()["message"]


# ---- kapan -----------------------------------------------------------------------
async def test_changes_are_grouped(w):
    w.setup()
    await w.idle()
    for _ in range(3):
        w.add()
        w.sync._mark()
        await w.step(4)
    assert w.calls == []
    assert await w.step(5) == pytest.approx(1)
    await w.step(1)
    assert [c[0] for c in w.calls] == ["read", "write", "close"]


async def test_constant_changes_wait_a_minute_at_most(w):
    w.setup()
    await w.idle()
    for _ in range(11):
        w.add()
        w.sync._mark()
        await w.step(5)
    assert w.calls == []
    w.sync._mark()
    await w.step(5)
    assert ("write", A) in w.calls


async def test_manual_mode_waits_for_the_button(w):
    w.bot()
    w.setup(auto=False)
    w.add()
    w.sync._retry[0] = w.now
    await w.step()
    w.sync._mark()
    await w.step(60)
    assert w.calls == [] and w.year()["state"] == "pending"
    w.fail[A] = OFFLINE
    w.sync.request({})
    assert w.sync.running
    await w.step()
    assert w.calls == [("read", A), ("close",)] and not w.sync.running and w.year()["state"] == "error"
    for _ in range(40):
        await w.step(3600)
    assert len(w.calls) == 2 and w.sent == []
    w.fail.clear()
    w.sync.request({})
    await w.step()
    assert w.column(ALL) == ["Kopi"]


async def test_retries_back_off_and_recover(w):
    w.setup()
    w.add()
    w.fail[A] = OFFLINE
    w.sync._retry[0] = w.now
    delay, tried = await w.step(), [w.now]
    while len(tried) < 9:   # di antaranya ada pemeriksaan tiap jam yang tidak menghubungi Google
        w.calls.clear()
        delay = await w.step(delay)
        if w.calls:
            tried.append(w.now)
    assert [b - a for a, b in zip(tried, tried[1:])] == [60, 120, 240, 480, 960, 1920, 3600, 3600]
    w.fail.clear()
    await w.step(3600)
    assert w.year()["state"] == "ok"
    w.fail[A] = (*OFFLINE, 500)
    w.add()
    w.sync._mark()
    assert await w.step(10) == 500


async def test_permanent_problem_waits_for_the_owner(w):
    w.setup()
    w.add()
    w.fail[A] = DENIED
    await w.sync.sync("auto")
    w.calls.clear()
    for _ in range(5):
        await w.step(3600)
    assert w.calls == []
    w.fail.clear()
    w.sync._mark()   # simpan setting juga memanggil changed()
    await w.step(10)
    assert w.year()["state"] == "ok"


async def test_problem_clears_when_the_content_is_back(w):
    w.setup()
    ids = [w.add(f"T{i}") for i in range(3)]
    await w.sync.sync("auto")
    w.fail[A] = DENIED
    w.edit(ids[0], "Lain")
    await w.sync.sync("auto")
    w.edit(ids[0], "T0")
    w.fail.clear()
    await w.sync.sync("auto")
    assert w.year()["state"] == "ok"


# ---- pesan ke pemilik ------------------------------------------------------------
async def test_offline_for_thirty_hours(w):
    w.bot()
    w.setup()
    w.add()
    w.fail[A] = OFFLINE
    w.sync._retry[0] = w.now
    await w.step()
    for hour in range(30):
        await w.step(3600)
        assert len(w.sent) == (1 if hour >= 23 else 0)
    w.restart()
    w.sync._retry[0] = w.now
    await w.step()
    assert len(w.sent) == 1 and w.sent[0][0] == 77 and "2026" in w.sent[0][1]
    w.fail.clear()
    await w.step(3600)
    assert w.year()["state"] == "ok" and not w.state().told and len(w.sent) == 1


async def test_brake_is_told_once(w):
    w.bot()
    w.setup()
    a = w.add()
    await w.sync.sync("auto")
    w.delete(a)
    await w.sync.sync("auto")
    await w.sync.sync("auto")
    assert len(w.sent) == 1 and "1 transaksi" in w.sent[0][1]


async def test_new_year_without_a_file_is_told_once(w):
    w.bot()
    w.setup()
    w.add("Lama", at=wib_ts(datetime(2024, 5, 1)))
    await w.sync.sync("auto")
    assert w.sent == []
    w.now = float(NEXT_YEAR + 60)
    w.add(at=NEXT_YEAR)
    await w.sync.sync("auto")
    await w.sync.sync("auto")
    assert len(w.sent) == 1 and "2027" in w.sent[0][1]


@pytest.mark.parametrize("key, links", [(False, {"2025": A}), (True, {"2025": ""})])
async def test_unconfigured_backup_is_silent(w, key, links):
    w.bot()
    w.setup({y: link(i) if i else "" for y, i in links.items()}, key=key)
    w.add()
    await w.sync.sync("auto")
    assert w.sent == [] and w.calls == []


async def test_message_waits_for_a_working_bot(w):
    w.setup()
    a = w.add()
    await w.sync.sync("auto")
    w.delete(a)
    await w.sync.sync("auto")
    assert w.sent == [] and not w.state().told
    w.bot()
    w.telegram_down = True
    await w.step(3600)
    assert w.sent == [] and not w.state().told
    w.telegram_down = False
    await w.step(3600)
    assert len(w.sent) == 1 and w.state().told


# ---- proses latar ----------------------------------------------------------------
async def until(check):
    async with asyncio.timeout(5):
        while not check():
            await asyncio.sleep(0.001)


async def test_start_sends_what_was_left_and_button_wakes_it(w):
    w.setup()
    w.add()
    await w.sync.start()
    try:
        await until(lambda: w.column(ALL) == ["Kopi"] if w.books[A].tabs else False)
        await until(lambda: w.sync._check_at)   # putarannya selesai: koneksi SQLite test dipakai bersama antar thread
        w.add("Teh")
        w.sync.request({})
        await until(lambda: w.column(ALL) == ["Kopi", "Teh"])
    finally:
        await w.sync.stop()
    w.sync.changed()   # sesudah berhenti: diam


async def test_stop_while_google_hangs(w):
    w.setup()
    w.add()
    hang = asyncio.Event()

    async def read(self, sheet_id):
        hang.set()
        await asyncio.Event().wait()
    Hanging = type("Hanging", (Client,), {"read": read})
    w.sync._make_client = lambda email, key: Hanging(w)
    await w.sync.start()
    await asyncio.wait_for(hang.wait(), 5)
    async with asyncio.timeout(2):
        await w.sync.stop()
    assert w.calls == [("close",)] and not w.sync.running


async def test_database_failure_does_not_end_the_loop(w, monkeypatch):
    w.setup()
    w.add()
    real, broken = sync_module.run_db, [True]

    async def run_db(sf, fn):
        if broken:
            raise OperationalError("x", {}, Exception("putus"))
        return await real(sf, fn)
    monkeypatch.setattr(sync_module, "run_db", run_db)
    w.sync._retry[0] = w.now
    assert await w.step() == 60 and not w.sync.running
    broken.clear()
    await w.step(60)
    assert w.column(ALL) == ["Kopi"]


def test_app_reports_changes_after_commit_only(session_factory, env):
    sheets, seen = SheetSync(session_factory), []
    sheets.changed = lambda: seen.append("changed")
    app = create_app(session_factory, env, sheets=sheets)
    app.state.hub.publish = lambda *a: seen.append(a[0])
    with session_factory() as s:
        ledger.create(s, TxInput("out", NOW, "Kopi", 5000), NOW)
        s.rollback()
        assert seen == []
        ledger.create(s, TxInput("out", NOW, "Kopi", 5000), NOW)
        s.commit()
    assert seen == ["transactions", "changed"]
    sheets.on_change()
    assert seen[-1] == "sheets" and app.state.sheets is sheets


# ---- temuan review ---------------------------------------------------------------
def month_tab(w, title="2026-12"):
    return [r[3] for r in w.books[A].values(title)[5:]]


async def test_month_tab_follows_after_a_lost_reply(w):
    w.setup()
    w.add("Kopi")
    await w.sync.sync("auto")
    gone, w.lost_reply = w.add("Batal", 9000), True
    await w.sync.sync("auto")
    w.lost_reply = False
    w.delete(gone)
    await w.sync.sync("auto")
    assert month_tab(w) == ["Kopi"] and w.books[A].values("2026-12")[1] == ["Keluar", 5000] and w.column(DELETED) == ["Batal"]


async def test_app_killed_right_after_writing(w):
    w.setup()
    w.add("Kopi")
    await w.sync.sync("auto")
    gone, real = w.add("Batal"), w.sync._save

    async def killed(j, state):
        if state.synced:   # sudah tertulis di Google, belum tercatat di sini
            raise asyncio.CancelledError
        await real(j, state)
    w.sync._save = killed
    with pytest.raises(asyncio.CancelledError):
        await w.sync.sync("auto")
    w.delete(gone)
    w.restart()
    assert w.year()["state"] == "pending"
    await w.sync.sync("auto")
    assert w.column(ALL) == month_tab(w) == ["Kopi"] and w.column(DELETED) == ["Batal"]


async def test_restored_database_refreshes_every_month(w):
    w.setup()
    a = w.add("Kopi")
    old = w.state()
    await w.sync.sync("auto")
    before = w.state()
    w.add("Hilang saat dipulihkan", at=NOV)
    await w.sync.sync("auto")
    with w.sf() as s:   # database kembali ke backup lama, termasuk statusnya
        ledger.delete(s, a + 1)
        config.save_state(s, 2026, before)
        s.commit()
    w.edit(a, "Teh")
    await w.sync.sync("auto")
    assert month_tab(w, "2026-11") == [] and month_tab(w) == ["Teh"] and old.ok_ts is None


async def test_approval_survives_a_network_failure(w):
    w.bot()
    w.setup()
    ids = [w.add(f"T{i}") for i in range(20)]
    await w.sync.sync("auto")
    w.delete(*ids[:12])
    await w.sync.sync("auto")
    w.fail[A] = OFFLINE
    await w.sync.sync("manual", {2026: 12})
    w.fail.clear()
    await w.step(60)
    assert w.year()["state"] == "ok" and len(w.column(DELETED)) == 12


async def test_growing_loss_after_an_approval_asks_again(w):
    w.bot()
    w.setup()
    ids = [w.add(f"T{i}") for i in range(20)]
    await w.sync.sync("auto")
    w.delete(*ids[:12])
    await w.sync.sync("auto")
    w.fail[A] = OFFLINE
    await w.sync.sync("manual", {2026: 12})
    w.fail.clear()
    w.delete(ids[12])
    await w.step(60)
    assert w.year()["missing"] == 13 and len(w.column(ALL)) == 20 and len(w.sent) == 2
    w.delete(ids[13])
    await w.sync.sync("auto")
    assert w.year()["state"] == "blocked" and len(w.sent) == 2


async def test_unreadable_key_is_reported(w, secret_key_file):
    w.setup()
    w.add()
    await w.sync.sync("auto")
    secret_key_file.unlink()
    w.restart()
    w.sync._retry[0] = w.now
    await w.step()
    assert w.year()["state"] == "error" and "File kunci" in w.year()["message"]
    w.bot()   # token bot diisi ulang, file kunci belum
    for _ in range(25):
        await w.step(3600)
    assert len(w.sent) == 1 and "File kunci" in w.sent[0][1]
    w.setup()
    await w.sync.sync("auto")
    assert w.year()["state"] == "ok"


async def test_state_of_another_file_is_not_trusted(w):
    w.setup()
    w.add()
    await w.sync.sync("auto")
    old = w.state()
    with w.sf() as s:
        config.save(s, {"links": {"2026": link(C)}})
        config.save_state(s, 2026, old)   # tersimpan tepat setelah link diganti
    assert w.year()["state"] == "pending"
    await w.sync.sync("auto")
    assert w.column(ALL, C) == ["Kopi"]


async def test_stop_lets_a_write_finish(w):
    w.setup()
    w.add()
    writing = asyncio.Event()

    async def write(self, sheet_id, requests):
        writing.set()
        await asyncio.sleep(0.05)
        self.w.books[sheet_id].apply(requests)
    Slow = type("Slow", (Client,), {"write": write})
    w.sync._make_client = lambda email, key: Slow(w)
    await w.sync.start()
    await asyncio.wait_for(writing.wait(), 5)
    await w.sync.stop()
    assert w.column(ALL) == ["Kopi"] and w.year()["state"] == "ok"


async def test_unexpected_error_names_the_place(w, caplog):
    w.setup()
    w.add()

    def boom():
        raise KeyError("Rahasia")
    w.during_read = boom
    await w.sync.sync("auto")
    assert "KeyError" in caplog.text and "test_sheets_sync.py:" in caplog.text and "Rahasia" not in caplog.text


async def test_missing_main_tab_rewrites_every_month(w):
    w.setup()
    w.add("Kopi")
    gone = w.add("Lama", at=NOV)
    await w.sync.sync("auto")
    w.books[A].tabs = [t for t in w.books[A].tabs if t["title"] != ALL]   # dihapus pemilik di Google Sheets
    w.delete(gone)
    await w.sync.sync("auto")
    assert month_tab(w, "2026-11") == [] and w.column(ALL) == ["Kopi"]


async def test_failure_after_an_approval_is_told_again(w):
    w.bot()
    w.setup()
    ids = [w.add(f"T{i}") for i in range(20)]
    await w.sync.sync("auto")
    w.delete(*ids[:12])
    await w.sync.sync("auto")
    w.fail[A] = DENIED
    await w.sync.sync("manual", {2026: 12})
    for _ in range(26):
        await w.step(3600)
    assert len(w.sent) == 2 and DENIED[0] in w.sent[1][1]


BOTH = {"2026": link(A), "2027": link(B)}


async def test_one_year_button_leaves_other_files_alone(w):
    w.setup(BOTH)
    w.add("Kopi")
    w.add("Teh", at=NEXT_YEAR)
    await w.idle()
    w.sync.request({}, {2027})
    assert w.sync.running
    await w.step()
    assert w.calls == [("read", B), ("write", B), ("close",)] and not w.sync.running
    assert w.year(2027)["last"]["how"] == "manual" and w.year(2026)["last"]["how"] == "auto"


async def test_one_year_button_keeps_waiting_changes_of_other_years(w):
    w.setup(BOTH)
    await w.idle()
    w.add("Kopi")
    w.sync._mark()
    w.sync.request({}, {2027})
    await w.step()
    assert w.column(ALL) == []
    await w.step(10)
    assert w.column(ALL) == ["Kopi"]


async def test_one_year_button_keeps_the_retry_of_other_years(w):
    w.setup(BOTH)
    await w.idle()
    w.add("Kopi")
    w.fail[A] = OFFLINE
    await w.sync.sync("auto")
    w.sync.request({}, {2027})
    await w.step()
    w.fail.clear()
    await w.step(60)
    assert w.column(ALL) == ["Kopi"]


@pytest.mark.parametrize("first, second, read", [({2026}, {2027}, [A, B]), ({2027}, None, [A, B]), (None, {2027}, [A, B]),
                                                 ({2027}, {2027}, [B])])
async def test_buttons_pressed_together_are_combined(w, first, second, read):
    w.setup(BOTH)
    await w.idle()
    w.sync.request({}, first)
    w.sync.request({}, second)
    await w.step()
    assert [c[1] for c in w.calls if c[0] == "read"] == read

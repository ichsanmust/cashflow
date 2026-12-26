import asyncio
import os
from datetime import datetime
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy.exc import OperationalError

from cashflow import categories, drafts
from cashflow.ai.receipt import NotConfigured, ReadFailed, Receipt
from cashflow.bot import handler as handler_module
from cashflow.bot.handler import READING, Handler
from cashflow.bot.telegram import TelegramError
from cashflow.models import Base, Draft, Setting, Transaction
from cashflow.settings_store import save_settings
from cashflow.timeutil import wib_ts
from conftest import NOW

OWNER = 987654321
RECEIPT = Receipt("in", NOW - 3600, "Gaji Desember", 1_000_000, 30_000, "pajak", 970_000)


def jpeg():
    out = BytesIO()
    Image.new("RGB", (80, 90), "white").save(out, "JPEG")
    return out.getvalue()


class FakeTelegram:
    """Mencatat panggilan dan menyimpan isi chat seperti yang dilihat pemilik."""

    def __init__(self):
        self.calls, self.chat, self.toasts, self.fail = [], {}, [], []
        self.files = {}

    def _maybe_fail(self, method):
        self.calls.append(method)
        for i, (name, error) in enumerate(self.fail):
            if name == method:
                del self.fail[i]
                raise error

    async def send(self, chat_id, text, buttons=None, html=False):
        self._maybe_fail("send")
        assert chat_id == OWNER or "Chat ID" in text
        mid = 1000 + len(self.chat)
        self.chat[mid] = (text, buttons or [])
        return mid

    async def edit(self, chat_id, message_id, text, buttons=None, html=False):
        self._maybe_fail("edit")
        self.chat[message_id] = (text, buttons or [])

    async def answer(self, callback_id, text=""):
        self._maybe_fail("answer")
        self.toasts.append(text)

    async def download(self, file_id):
        self._maybe_fail("download")
        return self.files.get(file_id, jpeg())

    @property
    def last(self):
        return self.chat[max(self.chat)][0]


class Bot:
    def __init__(self, sf, read=None):
        self.sf, self.tg, self.seen = sf, FakeTelegram(), []

        async def ok(st, images, now, source_hash):
            self.seen.append((images, now))
            return RECEIPT
        self.h = Handler(sf, self.tg, read=read or ok, now=lambda: NOW + 9)
        self.mid = 0

    def msg(self, sender=OWNER, chat_type="private", chat=None, **body):
        self.mid += 1
        return {"update_id": self.mid, "message": {
            "message_id": self.mid, "date": NOW, "from": {"id": sender},
            "chat": {"id": chat or sender, "type": chat_type}, **body}}

    async def text(self, text, **kw):
        await self.h.handle(self.msg(text=text, **kw))

    async def photo(self, **kw):
        sizes = [{"file_id": "kecil", "width": 90, "height": 90}, {"file_id": "besar", "width": 900, "height": 1200}]
        await self.h.handle(self.msg(photo=sizes, **kw))
        await self.h.process_reading()

    async def tap(self, card, label, sender=OWNER):
        data = {t: d for row in self.tg.chat[card][1] for t, d in row}[label]
        await self.press(card, data, sender)

    async def press(self, card, data, sender=OWNER):
        await self.h.handle({"update_id": 1, "callback_query": {
            "id": "cb", "from": {"id": sender}, "data": data,
            "message": {"message_id": card, "chat": {"id": sender, "type": "private"}}}})

    def rows(self, model):
        with self.sf() as s:
            return s.query(model).order_by(model.id).all()


@pytest.fixture
def bot(session_factory):
    with session_factory() as s:
        save_settings(s, {"telegram_chat_id": str(OWNER)})
    return Bot(session_factory)


def answering(session_factory, error):
    async def read(st, images, now, source_hash):
        raise error
    return Bot(session_factory, read)


async def test_photo_to_saved_transaction(bot):
    await bot.photo()
    (card, (text, _)), = bot.tg.chat.items()   # "Membaca struk…" diganti, bukan pesan baru
    assert text.startswith("<b>Pemasukan</b>\n") and "Total    : Rp 970.000" in text
    assert bot.rows(Transaction) == [] and "Simpan" not in str(bot.tg.chat[card][1])
    await bot.tap(card, "Saving")
    await bot.tap(card, "Simpan")
    t, = bot.rows(Transaction)
    assert (t.tx_type, t.amount, t.deduction, t.created_ts, t.category_id) == ("in", 1_000_000, 30_000, NOW + 9, 3)
    assert bot.tg.chat[card][0].startswith("<b>Pemasukan tersimpan</b>") and bot.tg.chat[card][1] == [] and bot.tg.toasts == ["", "Tersimpan"]


async def test_reading_message_first_and_largest_photo_used(bot):
    await bot.h.handle(bot.msg(photo=[{"file_id": "a", "width": 9, "height": 9}, {"file_id": "b", "width": 5, "height": 5}]))
    assert bot.tg.last == READING and bot.rows(Draft)[0].file_id == "a"
    assert bot.h.wake.is_set()


async def test_double_tap_makes_one_transaction(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:cat:1")
    await bot.press(1000, "d:1:save")
    await bot.press(1000, "d:1:save")
    assert len(bot.rows(Transaction)) == 1 and " tersimpan</b>" in bot.tg.last


async def test_image_is_never_stored(bot):
    before = {os.path.join(p, f) for p, _, fs in os.walk("data") for f in fs}
    data = jpeg()
    bot.tg.files["besar"] = data
    await bot.photo()
    with bot.sf() as s:
        dump = [str(v) for t in Base.metadata.sorted_tables for row in s.execute(t.select()) for v in row]
    assert not any("JFIF" in v or "/9j/" in v or len(v) > 300 for v in dump)
    assert {os.path.join(p, f) for p, _, fs in os.walk("data") for f in fs} == before


async def test_other_users_ignored(bot):
    await bot.text("keluar 25rb kopi")
    n = len(bot.tg.calls)
    await bot.text("keluar 25rb kopi", sender=5)
    await bot.text("/start", sender=5)
    await bot.photo(sender=5)
    await bot.press(1000, "d:1:save", sender=5)
    assert len(bot.tg.calls) == n and len(bot.rows(Draft)) == 1 and bot.rows(Transaction) == []


async def test_group_chat_ignored(bot):
    await bot.text("keluar 25rb kopi", chat=-100, chat_type="group")
    await bot.text("keluar 25rb kopi", chat=-100, chat_type="private")
    assert bot.tg.calls == [] and bot.rows(Draft) == []


async def test_start_shows_chat_id_only_when_unset(session_factory):
    bot = Bot(session_factory)
    await bot.text("keluar 25rb kopi", sender=55)
    await bot.photo(sender=55)
    assert bot.tg.calls == [] and bot.rows(Draft) == []
    await bot.text("/start", sender=55)
    assert "55" in bot.tg.last and "Setting" in bot.tg.last
    with session_factory() as s:
        save_settings(s, {"telegram_chat_id": str(OWNER)})
    await bot.text("/start")
    assert str(OWNER) not in bot.tg.last and "keluar 25rb makan siang" in bot.tg.last


async def test_edit_amount(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:cat:1")
    await bot.tap(1000, "Ubah")
    await bot.tap(1000, "Nilai")
    assert "Ketik nilainya" in bot.tg.chat[1000][0]
    await bot.text("30rb")
    assert "Rp 30.000" in bot.tg.chat[1000][0] and [t for t, _ in bot.tg.chat[1000][1][2]] == ["Simpan", "Ubah", "Batal"]
    assert bot.rows(Draft)[0].amount == 30_000 and len(bot.tg.chat) == 1


async def test_change_type_twice_by_double_tap_stays_changed(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:type:in")
    await bot.press(1000, "d:1:type:in")
    assert bot.rows(Draft)[0].tx_type == "in" and "✓ Pemasukan" in str(bot.tg.chat[1000][1])


async def test_typed_time_uses_the_time_of_typing(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:f:time")
    later = bot.msg(text="1/1 00:05")
    later["message"]["date"] = wib_ts(datetime(2027, 1, 1, 0, 10))
    await bot.h.handle(later)
    assert "1 Jan 2027, 00:05" in bot.tg.chat[1000][0]


@pytest.mark.parametrize("button", ["save", "edit", "cancel", "back", "type:in"])
async def test_button_on_other_card_ends_edit(bot, button):
    await bot.text("keluar 25rb A")
    await bot.text("keluar 50rb B")
    await bot.press(1000, "d:1:f:amount")
    await bot.press(1001, f"d:2:{button}")
    assert "Ketik" not in bot.tg.chat[1000][0]   # kartu A tidak lagi menunggu
    await bot.text("99rb")
    a, b = bot.rows(Draft)
    assert (a.amount, b.amount) == (25_000, 50_000) and "Format tidak dikenali" in bot.tg.last


async def test_new_transaction_while_editing_is_not_a_description(bot):
    await bot.text("keluar 25rb A")
    await bot.press(1000, "d:1:f:description")
    await bot.text("keluar 50rb B")
    a, b = bot.rows(Draft)
    assert (a.description, a.editing, b.description) == ("A", None, "B") and "Ketik" not in bot.tg.chat[1000][0]


async def test_invalid_edit_value_keeps_draft(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:f:time")
    await bot.text("kemarin")
    assert "25/12/2026 18:30" in bot.tg.last
    d, = bot.rows(Draft)
    assert d.editing == "time" and d.occurred_ts == NOW
    await bot.text("18:30")
    assert bot.rows(Draft)[0].editing is None


async def test_heic_file_explained(bot):
    bot.tg.files["h"] = b"\x00\x00\x00\x18ftypheic" + b"\x00" * 60
    await bot.h.handle(bot.msg(document={"file_id": "h", "file_size": 70}))
    await bot.h.process_reading()
    assert "sebagai foto" in bot.tg.last and bot.rows(Draft)[0].status == "failed"


async def test_big_file_refused_before_download(bot):
    await bot.h.handle(bot.msg(document={"file_id": "h", "file_size": 11 * 1024 * 1024}))
    assert "10 MB" in bot.tg.last and bot.rows(Draft) == []


async def test_other_message_kinds_get_help(bot):
    await bot.h.handle(bot.msg(sticker={"file_id": "s"}))
    assert "Kirim foto struk" in bot.tg.last


async def test_album_makes_one_card_per_photo(bot):
    for _ in range(3):
        await bot.photo(media_group_id="x")
    assert len(bot.tg.chat) == 3 and [d.status for d in bot.rows(Draft)] == ["open"] * 3


async def test_caption(bot):
    await bot.photo(caption="THR")
    assert bot.tg.last.split("\n")[1] == "THR"


async def _configured(session_factory):
    with session_factory() as s:
        save_settings(s, {"telegram_chat_id": str(OWNER)})


async def test_ai_failure_offers_manual_format(session_factory):
    await _configured(session_factory)
    bot = answering(session_factory, ReadFailed("AI HTTP 500", "rincian"))
    await bot.photo()
    assert "keluar 25rb makan siang" in bot.tg.last and len(bot.tg.chat) == 1 and bot.rows(Draft)[0].status == "failed"


async def test_ai_not_configured_mentions_setting(session_factory):
    await _configured(session_factory)
    bot = answering(session_factory, NotConfigured("Lengkapi di menu Setting."))
    await bot.photo()
    assert "Setting" in bot.tg.last and "keluar 25rb makan siang" in bot.tg.last


async def test_unexpected_error_does_not_stop_the_queue(session_factory):
    await _configured(session_factory)
    bot = answering(session_factory, RuntimeError("x"))
    await bot.photo()
    await bot.photo()
    assert [d.status for d in bot.rows(Draft)] == ["failed", "failed"]


async def test_text_works_without_ai(session_factory):
    await _configured(session_factory)
    bot = answering(session_factory, NotConfigured("Lengkapi di menu Setting."))
    await bot.text("keluar 10.000 transfer admin 1000")
    await bot.press(1000, "d:1:cat:1")
    await bot.tap(1000, "Simpan")
    t, = bot.rows(Transaction)
    assert (t.amount, t.deduction, t.occurred_ts) == (10_000, 1_000, NOW)


async def test_unknown_text_gets_examples(bot):
    await bot.text("halo")
    assert "keluar 25rb makan siang" in bot.tg.last and bot.rows(Draft) == []


async def test_same_update_twice_makes_one_draft(bot):
    for update in (bot.msg(text="keluar 25rb kopi"), bot.msg(photo=[{"file_id": "a", "width": 9, "height": 9}])):
        await bot.h.handle(update)
        await bot.h.handle(update)
    assert len(bot.rows(Draft)) == 2 and len(bot.tg.chat) == 2


async def test_card_is_sent_when_update_is_retried_after_network_failure(bot):
    update = bot.msg(text="keluar 25rb kopi")
    bot.tg.fail = [("send", TelegramError(0, "ConnectError"))]
    with pytest.raises(TelegramError):
        await bot.h.handle(update)
    await bot.h.handle(update)
    assert len(bot.rows(Draft)) == 1 and "Rp 25.000" in bot.tg.last


async def test_deleted_card_is_sent_again(bot):
    await bot.text("keluar 25rb kopi")
    bot.tg.fail = [("edit", TelegramError(400, "message to edit not found"))]
    await bot.press(1000, "d:1:f:amount")
    await bot.text("30rb")
    assert "Rp 30.000" in bot.tg.chat[1001][0] and bot.rows(Draft)[0].card_message_id == 1001


async def test_expired_card(bot):
    for data in ("d:99:save", "d:1:hapus", "", "d:1:f:status"):
        await bot.press(1000, data)
    assert bot.tg.toasts == [handler_module.EXPIRED] * 4 and bot.rows(Transaction) == []


async def test_download_problem_keeps_waiting_when_temporary(bot):
    bot.tg.fail = [("download", TelegramError(0, "ConnectError"))]
    with pytest.raises(TelegramError):
        await bot.photo()
    assert bot.rows(Draft)[0].status == "reading"
    await bot.h.process_reading()
    assert bot.rows(Draft)[0].status == "open"
    bot.tg.fail = [("download", TelegramError(400, "file expired"))]
    await bot.photo()
    assert bot.rows(Draft)[1].status == "failed" and "kirim ulang" in bot.tg.last


async def _restart(bot):
    h = Handler(bot.sf, bot.tg, read=bot.h._read, now=bot.h._now)
    await h.process_reading()


async def test_result_is_delivered_after_restart(bot):
    bot.tg.fail = [("edit", TelegramError(0, "x"))]
    with pytest.raises(TelegramError):
        await bot.photo()
    assert bot.tg.last == READING and bot.rows(Draft)[0].status == "open"
    await _restart(bot)
    assert "Rp 970.000" in bot.tg.last and len(bot.seen) == 1 and len(bot.tg.chat) == 1
    n = len(bot.tg.calls)
    await _restart(bot)
    assert len(bot.tg.calls) == n   # cukup sekali


async def test_failure_reason_is_delivered_after_restart(session_factory):
    await _configured(session_factory)
    bot = answering(session_factory, ReadFailed("AI HTTP 500"))
    bot.tg.fail = [("edit", TelegramError(401, "x"))]
    with pytest.raises(TelegramError):
        await bot.photo()
    await _restart(bot)
    assert "AI HTTP 500" in bot.tg.last and "keluar 25rb makan siang" in bot.tg.last


@pytest.mark.parametrize("method", ["download", "edit"])
@pytest.mark.parametrize("status", [401, 404])   # 404: tokennya terpotong
async def test_wrong_token_keeps_pending_work(bot, method, status):
    bot.tg.fail = [(method, TelegramError(status, "x"))]
    with pytest.raises(TelegramError):
        await bot.photo()
    await _restart(bot)
    assert "Rp 970.000" in bot.tg.last


async def test_undeliverable_card_does_not_block_others(bot):
    bot.tg.fail = [("edit", TelegramError(403, "bot was blocked"))]
    await bot.photo()
    await bot.photo()
    assert "Rp 970.000" in bot.tg.last


async def test_replayed_edit_only_refreshes_the_card(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:f:amount")
    update = bot.msg(text="30rb")
    bot.tg.fail = [("edit", TelegramError(0, "x"))]
    with pytest.raises(TelegramError):
        await bot.h.handle(update)
    for _ in range(2):   # diulang karena jaringan, lalu sekali lagi karena app mati sebelum offset tersimpan
        await bot.h.handle(update)
        assert "Rp 30.000" in bot.tg.chat[1000][0] and len(bot.tg.chat) == 1


async def test_file_that_keeps_failing_does_not_block_others(bot):
    bot.tg.fail = [("download", TelegramError(502, "x"))] * 5
    for _ in range(4):
        with pytest.raises(TelegramError):
            await (bot.photo() if not bot.rows(Draft) else bot.h.process_reading())
    await bot.photo()
    assert [d.status for d in bot.rows(Draft)] == ["failed", "open"]


async def test_reader_never_sees_an_image_before_its_message_is_sent(bot):
    send = bot.tg.send

    async def slow(*a, **kw):
        await bot.h.process_reading()
        return await send(*a, **kw)
    bot.tg.send = slow
    await bot.photo()
    assert len(bot.tg.chat) == 1 and "Rp 970.000" in bot.tg.last


async def test_database_error_keeps_image_waiting(session_factory):
    await _configured(session_factory)
    bot = answering(session_factory, OperationalError("x", {}, Exception()))
    with pytest.raises(OperationalError):
        await bot.photo()
    assert bot.rows(Draft)[0].status == "reading"


async def test_image_that_kills_the_app_is_given_up(bot, monkeypatch):
    """App yang mati saat membuka gambar tidak boleh mengulang gambar yang sama selamanya."""
    class Killed(BaseException):
        pass

    def die(data):
        raise Killed
    monkeypatch.setattr(handler_module.images, "prepare", die)
    monkeypatch.setattr(handler_module.drafts, "opened", lambda *a: None)   # proses mati: tidak sempat dicatat
    with pytest.raises(Killed):
        await bot.photo()
    with pytest.raises(Killed):
        await _restart(bot)
    await _restart(bot)
    assert bot.rows(Draft)[0].status == "failed" and "tidak bisa dibuka" in bot.tg.last


async def test_network_trouble_is_not_counted_against_the_image(bot):
    for _ in range(4):
        bot.tg.fail = [("download", TelegramError(0, "ConnectError"))]
        with pytest.raises(TelegramError):
            await (bot.photo() if not bot.rows(Draft) else bot.h.process_reading())
    await bot.h.process_reading()
    assert bot.rows(Draft)[0].status == "open" and bot.rows(Draft)[0].attempts == 0


async def test_owner_is_told_when_an_update_is_skipped(bot):
    message = bot.msg(text="kopi")
    await bot.h.sorry(message)
    assert "Gagal diproses" in bot.tg.last
    await bot.h.sorry({"callback_query": {"id": "1", "from": {"id": OWNER}, "message": message["message"]}})
    assert "Gagal diproses" in bot.tg.toasts[-1]
    n = len(bot.tg.calls)
    await bot.h.sorry(bot.msg(sender=5, text="x"))
    assert len(bot.tg.calls) == n


async def test_cancel_is_not_hidden_by_a_database_error(bot, monkeypatch):
    def broken(*a):
        raise OperationalError("x", {}, Exception())

    async def cancelled(*a):
        raise asyncio.CancelledError
    monkeypatch.setattr(handler_module.drafts, "opened", broken)
    monkeypatch.setattr(handler_module.asyncio, "to_thread", cancelled)
    with pytest.raises(asyncio.CancelledError):
        await bot.photo()


async def test_transfer_is_saved_only_after_choosing_the_type(session_factory, bot):
    async def transfer(st, images, now, source_hash):
        return Receipt(None, NOW - 60, "Transfer dari A ke B", 50_000, 0, None, 50_000)
    bot.h._read = transfer
    await bot.photo()
    assert "Simpan" not in str(bot.tg.chat[1000][1])
    await bot.press(1000, "d:1:save")
    assert bot.rows(Transaction) == []
    await bot.tap(1000, "Pemasukan")
    await bot.press(1000, "d:1:cat:1")
    await bot.tap(1000, "Simpan")
    assert [(t.tx_type, t.amount) for t in bot.rows(Transaction)] == [("in", 50_000)]


async def test_card_left_behind_is_redrawn_when_telegram_recovers(bot):
    await bot.text("keluar 25rb makan")
    card = max(bot.tg.chat)
    tap = {"callback_query": {"id": "cb", "from": {"id": OWNER}, "data": "d:1:type:in",
                              "message": {"message_id": card, "chat": {"id": OWNER, "type": "private"}}}}
    bot.tg.fail = [("edit", TelegramError(502, "putus"))]
    with pytest.raises(TelegramError):
        await bot.h.handle(tap)
    assert bot.tg.last.startswith("<b>Pengeluaran</b>")
    bot.h.wake.clear()
    await bot.h.sorry(tap)   # poller menyerah setelah beberapa kali
    assert bot.h.wake.is_set()
    await bot.h.process_reading()
    assert bot.tg.last.startswith("<b>Pemasukan</b>") and bot.rows(Draft)[0].undelivered is False


async def test_skipped_typing_is_redrawn_too(bot):
    await bot.text("keluar 25rb makan")
    card = max(bot.tg.chat)
    await bot.tap(card, "Ubah")
    await bot.press(card, "d:1:f:amount")
    typed = bot.msg(text="30rb")
    bot.tg.fail = [("edit", TelegramError(502, "putus"))]
    with pytest.raises(TelegramError):
        await bot.h.handle(typed)
    await bot.h.sorry(typed)
    await bot.h.process_reading()
    assert "Rp 30.000" in bot.tg.chat[card][0]


async def test_other_card_does_not_hold_up_the_command(bot):
    await bot.text("keluar 25rb makan")
    first = max(bot.tg.chat)
    await bot.press(first, "d:1:f:amount")
    asking = bot.tg.chat[first][0]
    bot.tg.fail = [("edit", TelegramError(502, "putus"))]
    await bot.text("keluar 5rb parkir")
    assert "parkir" in bot.tg.last and bot.tg.chat[first][0] == asking
    await bot.h.process_reading()
    assert bot.tg.chat[first][0] != asking


async def test_redraw_ignores_cards_of_others_and_bad_data(bot):
    await bot.text("keluar 25rb makan")
    for data in ("d:99:save", "x", "d:1:save"):
        await bot.h.sorry({"callback_query": {"id": "cb", "from": {"id": 5}, "data": data}})
    assert bot.rows(Draft)[0].undelivered is False
    await bot.h.sorry({"callback_query": {"id": "cb", "from": {"id": OWNER}, "data": "d:99:save"}})


async def _slow_edit(bot, monkeypatch, before=None):
    """Edit pertama tertahan di jaringan sampai `go`."""
    go, real, held = asyncio.Event(), bot.tg.edit, []

    async def edit(*a, **kw):
        if not held:
            held.append(1)
            await go.wait()
        await real(*a, **kw)
    monkeypatch.setattr(bot.tg, "edit", edit)
    with bot.sf() as s:
        drafts.redraw(s, 1)
    reader = asyncio.create_task(bot.h.process_reading())
    while not held:
        await asyncio.sleep(0.01)
    return go, reader


async def test_old_card_never_lands_after_the_new_one(bot, monkeypatch):
    await bot.text("keluar 25rb makan")
    card = max(bot.tg.chat)
    await bot.press(card, "d:1:cat:1")
    go, reader = await _slow_edit(bot, monkeypatch)
    tap = asyncio.create_task(bot.press(card, "d:1:save"))
    while await bot.h._db(lambda s: s.get(Draft, 1).status) != "saved":   # bergiliran dengan bot: koneksi SQLite-nya sama
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    go.set()
    await asyncio.gather(reader, tap)
    assert "Simpan" not in [t for row in bot.tg.chat[card][1] for t, _ in row] and len(bot.rows(Transaction)) == 1


async def test_new_mark_survives_an_older_delivery(bot, monkeypatch):
    await bot.text("keluar 25rb makan")
    card = max(bot.tg.chat)
    await bot.press(card, "d:1:f:amount")
    asking = bot.tg.chat[card][0]
    go, reader = await _slow_edit(bot, monkeypatch)
    other = asyncio.create_task(bot.text("keluar 5rb parkir"))
    while await bot.h._db(lambda s: s.get(Draft, 1).editing):
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.05)
    go.set()
    await reader
    bot.tg.fail = [("edit", TelegramError(502, "putus"))]
    await other
    await bot.h.process_reading()
    assert bot.tg.chat[card][0] != asking and not any(d.undelivered for d in bot.rows(Draft))


async def test_card_that_keeps_failing_lets_images_through(bot, monkeypatch):
    await bot.text("keluar 25rb makan")
    card, real = max(bot.tg.chat), bot.tg.edit

    async def edit(chat_id, message_id, *a, **kw):
        if message_id == card:
            raise TelegramError(502, "putus")
        await real(chat_id, message_id, *a, **kw)
    monkeypatch.setattr(bot.tg, "edit", edit)
    with bot.sf() as s:
        drafts.redraw(s, 1)
    with pytest.raises(TelegramError):
        await bot.photo()
    first, image = bot.rows(Draft)
    assert first.undelivered and image.status == "open" and not image.undelivered


async def test_save_from_a_card_sent_before_categories(bot):
    await bot.text("keluar 25rb kopi")
    bot.tg.chat[1000] = ("kartu lama", [[("Simpan", "d:1:save")]])
    await bot.tap(1000, "Simpan")
    assert bot.rows(Transaction) == [] and bot.tg.toasts == ["Pilih kategori"]
    assert "- Pilih kategori" in bot.tg.last and [t for t, _ in bot.tg.chat[1000][1][1]] == ["Living", "Playing", "Saving"]


async def test_double_tap_on_a_category_keeps_it(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:cat:2")
    await bot.press(1000, "d:1:cat:2")
    assert bot.rows(Draft)[0].category_id == 2 and "✓ Playing" in str(bot.tg.chat[1000][1])
    assert "Kategori : Playing" in bot.tg.last


async def test_category_turned_off_while_the_card_is_open(bot):
    await bot.text("keluar 25rb kopi")
    await bot.press(1000, "d:1:cat:2")
    with bot.sf() as s:
        categories.change(s, 2, active=False)
        s.commit()
    await bot.tap(1000, "Simpan")
    assert bot.rows(Transaction) == [] and "Kategori : belum dipilih" in bot.tg.last and "Playing" not in str(bot.tg.chat[1000])
    await bot.press(1000, "d:1:cat:2")   # tombol dari kartu yang belum disegarkan
    assert "Simpan" not in str(bot.tg.chat[1000][1])


async def test_saved_card_keeps_showing_the_category(bot):
    await bot.text("keluar 25rb kopi")
    await bot.tap(1000, "Playing")
    await bot.tap(1000, "Simpan")
    assert "Kategori : Playing" in bot.tg.last and " tersimpan</b>" in bot.tg.last


async def test_editing_keeps_the_category(bot):
    await bot.text("keluar 25rb kopi")
    await bot.tap(1000, "Playing")
    await bot.press(1000, "d:1:f:amount")
    assert "Kategori : Playing" in bot.tg.last
    await bot.text("30rb")
    await bot.press(1000, "d:1:type:in")
    d, = bot.rows(Draft)
    assert (d.amount, d.tx_type, d.category_id) == (30_000, "in", 2)

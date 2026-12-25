import asyncio
import json
import logging
import time

import httpx
import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as SATimeout

from cashflow import drafts
from cashflow.bot import poller as poller_module
from cashflow.bot import telegram as telegram_module
from cashflow.bot.poller import Poller
from cashflow.bot.telegram import Telegram, TelegramError
from cashflow.models import Draft
from cashflow.settings_store import get_state, save_settings, set_state
from conftest import NOW

TOKEN = "123456789:" + "A" * 35
OTHER = "555555555:" + "B" * 35


def ok(result):
    return httpx.Response(200, json={"ok": True, "result": result})


def error(status, text="gagal"):
    return httpx.Response(status, json={"ok": False, "error_code": status, "description": text})


class Server:
    """Telegram tiruan: getUpdates menjawab dari antrean, lalu menggantung sampai dihentikan."""

    def __init__(self, *answers):
        self.answers, self.polls = list(answers), []

    async def __call__(self, req):
        token, method = req.url.path.split("/")[1][3:], req.url.path.split("/")[2]
        assert method == "getUpdates"
        self.polls.append((token, json.loads(req.content)))
        if self.answers:
            answer = self.answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        await asyncio.Event().wait()


class FakeHandler:
    fail = []
    handled = []
    told = []
    readings = 0

    def __init__(self, sf, tg):
        self.wake = asyncio.Event()

    async def handle(self, update):
        type(self).handled.append(update["update_id"])
        if type(self).fail:
            raise type(self).fail.pop(0)

    async def sorry(self, update):
        type(self).told.append(update["update_id"])
        raise TelegramError(0, "ConnectError")   # memberi tahu pun gagal: putarannya tetap jalan

    async def process_reading(self):
        type(self).readings += 1


class Setup:
    def __init__(self, sf, *answers):
        self.sf, self.server, self.pauses = sf, Server(*answers), []
        FakeHandler.fail, FakeHandler.handled, FakeHandler.told, FakeHandler.readings = [], [], [], 0
        self.on_sleep = lambda: None
        self.poller = Poller(sf, http=httpx.AsyncClient(transport=httpx.MockTransport(self.server)), sleep=self.sleep,
                             make_handler=FakeHandler)

    async def sleep(self, seconds):
        self.pauses.append(seconds)
        self.on_sleep()
        await asyncio.sleep(0)

    def save(self, **changes):
        with self.sf() as s:
            save_settings(s, changes)

    async def until(self, check):
        async with asyncio.timeout(5):
            while not check():
                await asyncio.sleep(0.001)

    async def run(self, check):
        await self.poller.start()
        try:
            await self.until(check)
            return self.poller.status()
        finally:
            await self.poller.stop()


@pytest.fixture
def make(session_factory):
    def _make(*answers):
        s = Setup(session_factory, *answers)
        s.save(telegram_bot_token=TOKEN, bot_enabled=True)
        return s
    return _make


async def test_off_without_token_or_switch(session_factory, make):
    x = Setup(session_factory)
    assert (await x.run(lambda: len(x.pauses) > 2))["state"] == "off"
    y = make()
    y.save(bot_enabled=False)
    assert (await y.run(lambda: len(y.pauses) > 2))["state"] == "off" and y.server.polls == []


async def test_offset_saved_after_handling_and_resumed(make, session_factory):
    x = make(ok([{"update_id": 7}, {"update_id": 8}]))
    assert (await x.run(lambda: len(x.server.polls) == 2)) == {"state": "ok", "detail": ""}
    assert FakeHandler.handled == [7, 8]
    first, second = (p for _, p in x.server.polls)
    assert "offset" not in first and first["timeout"] == 0 and second["offset"] == 9 and second["timeout"] == 25
    assert first["allowed_updates"] == ["message", "callback_query"]
    with session_factory() as s:
        assert get_state(s, "tg_offset:123456789") == 9
    y = make()
    await y.run(lambda: y.server.polls)
    assert y.server.polls[0][1]["offset"] == 9


async def test_confirmed_offset_is_forgotten(make, session_factory):
    """Setelah seminggu sepi, Telegram memilih nomor update baru secara acak, bisa lebih kecil dari yang lama."""
    x = make(ok([{"update_id": 700}]), ok([]), ok([{"update_id": 3}]))
    await x.run(lambda: len(x.server.polls) == 4)
    assert [p.get("offset") for _, p in x.server.polls] == [None, 701, None, 4] and FakeHandler.handled == [700, 3]
    y = make(ok([{"update_id": 9}]), ok([]))
    await y.run(lambda: len(y.server.polls) == 3)
    with session_factory() as s:
        assert get_state(s, "tg_offset:123456789") is None


async def test_drafts_of_another_bot_are_removed(make, session_factory):
    """Nomor pesan dihitung per bot, jadi draf bot lama bisa bentrok dengan pesan di bot baru."""
    def count():
        with session_factory() as s:
            return s.query(Draft).count()
    x = make()
    await x.run(lambda: x.server.polls)
    with session_factory() as s:
        drafts.new_reading(s, 1, 10, "f", None, int(time.time()), 5)
    y = make()
    await y.run(lambda: y.server.polls)
    assert count() == 1   # bot yang sama
    y = make()
    y.save(telegram_bot_token=OTHER)
    await y.run(lambda: y.server.polls)
    assert count() == 0


async def test_connect_is_complete_after_a_database_error(make, monkeypatch):
    x = make()
    real, count = poller_module.get_state, []

    def flaky(s, key):
        count.append(1)
        if len(count) == 1:
            raise OperationalError("x", {}, Exception())
        return real(s, key)
    monkeypatch.setattr(poller_module, "get_state", flaky)
    await x.run(lambda: FakeHandler.readings and x.server.polls)


async def test_token_revoked_while_handling_keeps_the_update(make, session_factory):
    x = make(ok([{"update_id": 7}]))
    FakeHandler.fail = [TelegramError(401, "x")]
    status = await x.run(lambda: x.poller.status()["state"] == "bad_token")
    assert status["state"] == "bad_token"
    with session_factory() as s:
        assert get_state(s, "tg_offset:123456789") is None


async def test_one_bad_update_is_skipped(make):
    x = make(ok([{"update_id": 7}, {"update_id": 8}]))
    FakeHandler.fail = [KeyError("x")]
    assert (await x.run(lambda: len(x.server.polls) == 2))["state"] == "ok"
    assert FakeHandler.handled == [7, 8]


@pytest.mark.parametrize("problem", [TelegramError(0, "ConnectError"), OperationalError("x", {}, Exception()),
                                     SATimeout()])
async def test_temporary_failure_retries_the_same_update(make, problem):
    x = make(ok([{"update_id": 7}]), ok([{"update_id": 7}]))
    FakeHandler.fail = [problem]
    await x.run(lambda: len(x.server.polls) == 3)
    assert FakeHandler.handled == [7, 7] and x.server.polls[1][1].get("offset") is None and x.server.polls[2][1]["offset"] == 8


async def test_update_that_keeps_failing_is_skipped_eventually(make):
    x = make(*[ok([{"update_id": 7}])] * 5)
    FakeHandler.fail = [TelegramError(500, "x")] * 5
    await x.run(lambda: len(x.server.polls) == 6)
    assert FakeHandler.told == [7] and FakeHandler.handled == [7] * 5 and x.server.polls[5][1]["offset"] == 8


async def test_status_for_401_and_409(make):
    x = make(error(401, "Unauthorized"))
    status = await x.run(lambda: len(x.pauses) > 3)
    assert status["state"] == "bad_token" and len(x.server.polls) == 1   # tidak mencoba lagi dengan token yang sama
    y = make(error(409, "Conflict"))
    seen = []
    y.on_sleep = lambda: seen.append(y.poller.status())
    await y.run(lambda: len(y.server.polls) == 2)
    assert seen == [{"state": "conflict",
                     "detail": "Token ini sedang dipakai app lain. Matikan Bot aktif di salah satunya."}] and y.pauses == [30]


async def test_rejected_token_is_tried_again_later(make, monkeypatch):
    monkeypatch.setattr(poller_module, "BAD_TOKEN_S", 0)
    x = make(error(401, "Unauthorized"), ok([]))
    status = await x.run(lambda: len(x.server.polls) == 3)
    assert status["state"] == "ok"


async def test_network_failure_backs_off_and_recovers(make):
    x = make(*[httpx.ConnectError(f"bot{TOKEN}")] * 8, ok([]))
    seen = []
    x.on_sleep = lambda: seen.append(x.poller.status())
    status = await x.run(lambda: len(x.server.polls) == 10)
    assert x.pauses == [1, 2, 4, 8, 16, 32, 60, 60] and status["state"] == "ok"
    assert seen[0]["state"] == "error" and TOKEN not in str(seen)


async def test_new_token_used_without_restart(make, session_factory):
    x = make(error(401))
    with session_factory() as s:
        set_state(s, "tg_offset:555555555", 40)
    x.on_sleep = lambda: x.save(telegram_bot_token=OTHER)
    await x.run(lambda: len(x.server.polls) == 2)
    assert x.server.polls[1][0] == OTHER and x.server.polls[1][1]["offset"] == 40


async def test_updates_left_alone_when_switched_off_while_waiting(make):
    x = make()

    async def answer(req):
        x.save(bot_enabled=False)
        return ok([{"update_id": 7}])
    x.poller._http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    assert (await x.run(lambda: x.pauses))["state"] == "off"
    assert FakeHandler.handled == []


async def test_reading_drafts_resume_after_restart(make, session_factory):
    x = make()
    await x.run(lambda: FakeHandler.readings == 1)   # tanpa menunggu gambar baru
    y = make()
    await y.poller.start()
    await y.until(lambda: FakeHandler.readings == 1)
    y.poller._handler.wake.set()
    await y.until(lambda: FakeHandler.readings == 2)
    await y.poller.stop()


async def test_cleanup_runs(make, monkeypatch):
    seen = []
    monkeypatch.setattr(drafts, "cleanup", lambda s, now: seen.append(now))
    x = make(ok([]), ok([]))
    await x.run(lambda: len(x.server.polls) == 3)
    assert len(seen) == 1


async def test_database_down_does_not_stop_the_loop(make, monkeypatch):
    x = make()
    real, count = poller_module.load_settings, []

    def flaky(s):
        count.append(1)
        if len(count) < 3:
            raise OperationalError("x", {}, Exception())
        return real(s)
    monkeypatch.setattr(poller_module, "load_settings", flaky)
    await x.run(lambda: x.server.polls)
    assert x.pauses == [1, 2]


async def test_token_never_logged(make, caplog):
    caplog.set_level(logging.DEBUG)
    x = make(httpx.ConnectError(f"https://api.telegram.org/bot{TOKEN}"), error(500, f"bot{TOKEN}"), error(401, TOKEN))
    await x.run(lambda: x.poller.status()["state"] == "bad_token")
    app_logs = "\n".join(r.getMessage() + str(r.exc_text or "") for r in caplog.records if not r.name.startswith("httpcore"))
    assert "bot Telegram" in app_logs and TOKEN not in app_logs


# ---- klien Telegram -----------------------------------------------------------------------
def client(handler):
    return Telegram(TOKEN, httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def test_card_is_escaped_monospace_with_buttons():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return ok({"message_id": 5})
    assert await client(handler).send(1, "a <b> & c", [[("Simpan", "d:1:save")]], pre=True) == 5
    assert seen == {"chat_id": 1, "text": "<pre>a &lt;b&gt; &amp; c</pre>", "parse_mode": "HTML",
                    "reply_markup": {"inline_keyboard": [[{"text": "Simpan", "callback_data": "d:1:save"}]]}}


async def test_edit_without_change_and_old_button_are_not_errors():
    await client(lambda r: error(400, "Bad Request: message is not modified")).edit(1, 2, "x")
    await client(lambda r: error(400, "query is too old")).answer("cb")
    with pytest.raises(TelegramError):
        await client(lambda r: error(400, "message to edit not found")).edit(1, 2, "x")


async def test_short_outage_is_retried(monkeypatch):
    pauses, answers = [], [error(502), httpx.Response(429, json={
        "ok": False, "description": "x", "parameters": {"retry_after": 7}}), ok({"message_id": 5})]

    async def sleep(s):
        pauses.append(s)
    monkeypatch.setattr(telegram_module.asyncio, "sleep", sleep)
    assert await client(lambda r: answers.pop(0)).send(1, "x") == 5 and pauses == [1, 7]


async def test_download_stops_at_the_limit(monkeypatch):
    monkeypatch.setattr(telegram_module, "MAX_BYTES", 10)

    def handler(req):
        if req.url.path.endswith("/getFile"):
            return ok({"file_path": "photos/a.jpg"})
        assert req.url.path == f"/file/bot{TOKEN}/photos/a.jpg"
        return httpx.Response(200, content=b"x" * 100)
    assert len(await client(handler).download("f")) > 10


async def test_missing_file_is_permanent():
    def handler(req):
        return ok({"file_path": "a"}) if req.url.path.endswith("/getFile") else httpx.Response(404)
    with pytest.raises(TelegramError) as e:
        await client(handler).download("f")
    assert e.value.status == 400


@pytest.mark.parametrize("answer", [httpx.Response(200, text="<html>"), httpx.Response(200, json=[1]), error(500, TOKEN)])
async def test_odd_answers_become_errors_without_token(answer):
    with pytest.raises(TelegramError) as e:
        await client(lambda r: answer).get_updates(None, 0)
    assert TOKEN not in str(e.value)


async def test_download_that_breaks_after_getfile_is_about_the_file():
    """Harus terhitung (>= 500), supaya satu file yang selalu putus tidak menahan gambar lain."""
    def answer(req):
        if "getFile" in req.url.path:
            return ok({"file_path": "x.jpg"})
        raise httpx.ReadTimeout(TOKEN)
    with pytest.raises(TelegramError) as e:
        await client(answer).download("f")
    assert e.value.status == 504 and TOKEN not in str(e.value)

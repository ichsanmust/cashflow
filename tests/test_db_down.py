"""Database yang mati atau menggantung tidak boleh menahan web dan bot."""
import asyncio
import socket
import time

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from cashflow import db
from cashflow.db import make_engine, make_session_factory, run_db
from cashflow.web.app import DB_MESSAGE, create_app


@pytest.fixture
def silent_mysql(monkeypatch):
    """Menerima sambungan, tetapi tidak pernah menjawab."""
    monkeypatch.setitem(db._MYSQL, "connect_args", {"connect_timeout": 1, "read_timeout": 1, "write_timeout": 1})
    with socket.create_server(("127.0.0.1", 0)) as server:
        yield f"mysql+pymysql://u:p@127.0.0.1:{server.getsockname()[1]}/x"


def test_mysql_always_has_time_limits(monkeypatch):
    seen = {}
    monkeypatch.setattr(db, "create_engine", lambda url, **kw: seen.update(kw))
    make_engine("mysql+pymysql://u:p@h/x")
    assert set(seen["connect_args"]) == {"connect_timeout", "read_timeout", "write_timeout"} and seen["pool_timeout"] == 10


async def test_other_pages_answer_while_the_database_hangs(silent_mysql, env):
    app = create_app(make_session_factory(make_engine(silent_mysql)), env)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url="http://testserver",
                                 cookies={"cashflow_session": "x" * 43}) as c:
        waiting = asyncio.create_task(c.get("/api/summary"))
        await asyncio.sleep(0.1)
        start = time.monotonic()
        assert (await c.get("/login")).status_code == 200
        assert time.monotonic() - start < 0.5 and not waiting.done()
        r = await waiting
    assert r.status_code == 503 and r.json() == {"detail": DB_MESSAGE}


async def test_run_db_leaves_the_loop_free(session_factory):
    job = asyncio.create_task(run_db(session_factory, lambda s: time.sleep(0.3) or "beres"))
    start = time.monotonic()
    await asyncio.sleep(0.01)
    assert time.monotonic() - start < 0.2 and not job.done()
    assert await job == "beres"


async def test_cancelled_work_is_finished_first(session_factory):
    done = []
    job = asyncio.create_task(run_db(session_factory, lambda s: time.sleep(0.2) or done.append(1)))
    await asyncio.sleep(0.05)
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    assert done == [1]


async def test_errors_reach_the_caller(session_factory):
    def fail(s):
        raise OperationalError("x", {}, Exception())
    with pytest.raises(OperationalError):
        await run_db(session_factory, fail)

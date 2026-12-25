import pytest

from cashflow import ledger
from cashflow.ai import connections, receipt, usage
from cashflow.ai.llm import LLMError, LLMResult
from cashflow.ledger import TxInput
from cashflow.models import AIUsage
from conftest import NOW

GOOD = '{"jenis": "belanja", "nilai": 5000}'
CONN = dict(name="A", kind="openai", base_url="https://ai.example/v1", model="m-1", thinking="auto", api_key="sk-12345678")


@pytest.fixture
def ask(session, session_factory, monkeypatch):
    connections.save(session, CONN)

    async def run(*answers):
        queue = list(answers)

        class Client:
            async def chat(self, *_):
                a = queue.pop(0)
                if isinstance(a, Exception):
                    raise a
                return LLMResult(*a, 1)
        monkeypatch.setattr(connections, "client_for", lambda c: Client())
        return await connections.read_active(session_factory, [b"x"], NOW)
    return run


async def test_every_answer_is_counted_even_unusable_ones(ask, session):
    await ask(("bukan json", 100, 10), (GOOD, 200, 20))
    with pytest.raises(receipt.ReadFailed):
        await ask(("bukan json", 1, 2), LLMError("AI HTTP 500"))
    assert [(u.ts, u.model, u.input_tokens, u.output_tokens) for u in session.query(AIUsage)] == [
        (NOW, "m-1", 100, 10), (NOW, "m-1", 200, 20), (NOW, "m-1", 1, 2)]


async def test_unreported_tokens_are_marked(ask, session):
    for bad in (None, "12", -1, 1.5, True, 10**12):
        await ask((GOOD, bad, 5))
    got = usage.year(session, 2026)
    assert (got["calls"], got["input"], got["output"], got["unknown"]) == (6, 0, 30, 6)


async def test_a_failed_note_does_not_lose_the_receipt(ask, monkeypatch, session_factory):
    monkeypatch.setattr(usage, "AIUsage", None)
    assert (await ask((GOOD, 1, 1))).amount == 5000


async def test_summary_groups_by_wib_month(client, session_factory):
    for ts, i, o in ((NOW, 100, 10), (NOW, 50, 5), (1764521999, 7, 1), (1764522000, 3, 2), (1767200400, 9, 9)):
        await usage.record(session_factory, "m", i, o, ts)   # 30 Nov 2025 23:59:59, 1 Des 2025 00:00, 1 Jan 2026 00:00 WIB
    ai = client.get("/api/summary?year=2026").json()["ai"]
    assert ai == {"calls": 3, "input": 159, "output": 24, "unknown": 0, "months": [
        {"month": 1, "calls": 1, "input": 9, "output": 9, "unknown": 0}, {"month": 12, "calls": 2, "input": 150, "output": 15, "unknown": 0}]}
    assert [(m["month"], m["input"]) for m in client.get("/api/summary?year=2025").json()["ai"]["months"]] == [(11, 7), (12, 3)]
    assert client.get("/api/summary?year=2024").json()["ai"]["months"] == []


async def test_tokens_follow_the_file_to_its_transaction(client, session, session_factory):
    now, h, old = NOW, "a" * 64, "b" * 64
    for source_hash in (h, None, old):
        ledger.create(session, TxInput("out", now, "x", 5000), now, source_hash=source_hash)
    session.commit()
    await usage.record(session_factory, "m", 100, 10, now, h)
    await usage.record(session_factory, "m", None, 5, now, h)
    await usage.record(session_factory, "m", 7, 7, now)
    items = client.get("/api/transactions?month=2026-12").json()["items"]
    empty = {"calls": 0, "input": 0, "output": 0, "unknown": 0}
    assert sorted((i["ai"] for i in items), key=str) == sorted(
        [{"calls": 2, "input": 100, "output": 15, "unknown": 1}, None, empty], key=str)


async def test_reading_records_the_file(session, session_factory, monkeypatch):
    connections.save(session, CONN)

    class Client:
        async def chat(self, *_):
            return LLMResult(GOOD, 3, 4, 1)
    monkeypatch.setattr(connections, "client_for", lambda c: Client())
    await connections.read_active(session_factory, [b"x"], NOW, "c" * 64)
    assert usage.by_file(session, {"c" * 64})["c" * 64]["input"] == 3

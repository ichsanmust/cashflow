import json
from datetime import datetime

import pytest

from cashflow.ai import receipt
from cashflow.ai.llm import LLMError, LLMResult
from cashflow.ai.receipt import NotConfigured, ReadFailed, Receipt, parse, read
from cashflow.settings_store import AppSettings
from cashflow.timeutil import wib_ts
from conftest import NOW

SETTINGS = AppSettings(ai_kind="openai", ai_base_url="https://ai.example.com/v1/chat/completions", ai_model="m",
                       ai_api_key="sk-rahasia-123")
GOOD = '{"jenis":"belanja","keterangan":"Kopi","nilai":25000}'


def at(*parts):
    return wib_ts(datetime(*parts))


class FakeClient:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0

    async def chat(self, model, system, user, images=()):
        self.calls += 1
        self.seen = (model, system, user, images)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return LLMResult(answer, 1, 1, 1)


@pytest.mark.parametrize("amount", ["10000", '"10.000"', "10.000", '"Rp 10.000"', "10000.0", "-10000", '"-10.000"'])
def test_amount_forms(amount):   # AI sering menulis 10.000 sebagai angka JSON
    assert parse('{"jenis":"belanja","nilai":%s}' % amount, NOW).amount == 10_000


@pytest.mark.parametrize("amount", ["1.250.000", "1,250,000", "-1.250.000", "1.250.000,00", "1.250.000.00", "1250000"])
def test_grouped_millions_without_quotes(amount):   # bukan JSON yang sah, tetapi maksudnya jelas
    want = None if amount.endswith(".00") else 1_250_000
    assert parse('{"jenis":"belanja", "nilai": %s , "potongan":null}' % amount, NOW).amount == want


def test_grouped_payslip_and_untouched_text():
    r = parse('{"jenis":"slip_gaji","keterangan":"Gaji: 8.500.000, \\"net\\": 1.000.000,","nilai":8.500.000,"potongan":350.000,'
              '"total_tercetak":8.150.000}', NOW)
    assert (r.amount, r.deduction, r.printed_total) == (8_500_000, 350_000, 8_150_000)
    assert r.description == 'Gaji: 8.500.000, "net": 1.000.000,'


@pytest.mark.parametrize("amount", ["null", "0", "true", '"tidak ada"', "[1]", "NaN", "1e6", "99999999999999"])
def test_bad_amount_is_unread(amount):
    assert parse('{"jenis":"belanja","nilai":%s}' % amount, NOW).amount is None


def test_payslip():
    r = parse('```json\n{"jenis":"slip_gaji","waktu":"2026-12-25T09:00","keterangan":"Gaji Desember",'
              '"nilai":1000000,"potongan":30000,"keterangan_potongan":"pajak","total_tercetak":970000}\n```', NOW)
    assert r == Receipt("in", at(2026, 12, 25, 9, 0), "Gaji Desember", 1_000_000, 30_000, "pajak", 970_000)


def test_unread_fields_stay_empty():
    r = parse('{"jenis":null,"waktu":null,"keterangan":null,"nilai":null}', NOW)
    assert r == Receipt(None, None, "Tanpa keterangan", None, 0, None, None)


def test_description_is_cleaned():
    r = parse(json.dumps({"nilai": 1, "keterangan": "  Toko\n\n  A " + "x" * 300}), NOW)
    assert r.description.startswith("Toko A xxx") and len(r.description) == 255


@pytest.mark.parametrize("raw,want", [
    ("2026-12-25", (2026, 12, 25, 12, 0)), ("2026-12-25 08:15", (2026, 12, 25, 8, 15)),
    ("2026-12-25T08:15:30+07:00", (2026, 12, 25, 8, 15, 30)), ("2026-12-25T08:15:00Z", (2026, 12, 25, 8, 15))])
def test_time_is_the_printed_local_time(raw, want):
    assert parse(json.dumps({"nilai": 1, "waktu": raw}), NOW).occurred_ts == at(*want)


@pytest.mark.parametrize("raw", ["2031-01-01", "1999-12-31", "25/12/2026", "kemarin", "20261225", 5, None])
def test_bad_date_is_unread(raw):
    assert parse(json.dumps({"nilai": 1, "waktu": raw}), NOW).occurred_ts is None


def test_json_found_among_other_text():
    assert parse('<think>{"nilai": 1}</think>Ini hasilnya {contoh}: ' + GOOD + " semoga membantu", NOW).amount == 25_000


@pytest.mark.parametrize("text", [
    '{"nilai":1.250.000,"keterangan":"Belanja","rincian":[{"keterangan":"sabun","nilai":5000}]}',
    'Format: {"nilai":null}\nHasil: {"nilai":1.250.000,"keterangan":"x"}'])
def test_grouped_amount_is_not_replaced_by_another_object(text):
    assert parse(text, NOW).amount == 1_250_000


def test_stray_quote_before_the_json():
    assert parse('Pipa 5" : {"nilai":25000,"keterangan":"Total: 1.000, lunas"}', NOW).description == "Total: 1.000, lunas"
    assert parse('Pipa 5" : {"nilai":1.250.000,"keterangan":"Total: 1.000, lunas"}', NOW).amount == 1_250_000


@pytest.mark.parametrize("text", ["", "bukan json", "[]", "{}", '{"lain": 1}', '{"nilai": 1', '{"a":' * 20_000])
def test_parse_rejects(text):
    with pytest.raises(ValueError):
        parse(text, NOW)


async def test_read_sends_images_and_date():
    fake = FakeClient([GOOD])
    r = await read(SETTINGS, [b"img"], NOW, client=fake)
    assert (r.tx_type, r.amount, fake.calls) == ("out", 25_000, 1)
    model, system, user, images = fake.seen
    assert model == "m" and images == [b"img"]
    assert "transfer" in system and "2026-12-25" in user


@pytest.mark.parametrize("first", ["bukan json", LLMError("LLM HTTP 500")])
async def test_retry_succeeds(first):
    fake = FakeClient([first, GOOD])
    assert (await read(SETTINGS, [b"x"], NOW, client=fake)).amount == 25_000


@pytest.mark.parametrize("bad", ["bukan json", LLMError("LLM HTTP 500")])
async def test_retries_once_then_fails(bad):
    fake = FakeClient([bad, bad])
    with pytest.raises(ReadFailed):
        await read(SETTINGS, [b"x"], NOW, client=fake)
    assert fake.calls == 2


@pytest.mark.parametrize("missing", ["ai_base_url", "ai_model", "ai_api_key"])
async def test_not_configured(missing):
    st = AppSettings(**{**SETTINGS.__dict__, missing: ""})
    with pytest.raises(NotConfigured):
        await read(st, [b"x"], NOW, client=FakeClient([]))


def test_client_matches_kind():
    assert type(receipt.make_client(SETTINGS)).__name__ == "LLMClient"
    assert type(receipt.make_client(AppSettings(**{**SETTINGS.__dict__, "ai_kind": "anthropic"}))).__name__ == "AnthropicClient"


@pytest.mark.parametrize("kind,want", [("belanja", "out"), ("Slip Gaji", "in"), ("transfer", None), ("lain", None), (5, None)])
def test_transfer_direction_is_left_to_the_owner(kind, want):
    assert parse(json.dumps({"jenis": kind, "nilai": 5}), NOW).tx_type == want

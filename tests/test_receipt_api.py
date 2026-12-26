from io import BytesIO

import pytest
from PIL import Image

from cashflow.ai import connections, images, receipt
from cashflow.ai.receipt import ReadFailed, Receipt
from cashflow.models import Draft, Transaction
from conftest import NOW

URL = "/api/receipt"


def jpeg():
    out = BytesIO()
    Image.new("RGB", (80, 90), "white").save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def answer(monkeypatch):
    """Jawaban AI berikutnya; Exception dilempar."""
    box = [Receipt("out", NOW - 3600, "Toko A", 25_000, 1_000, "admin", 26_000)]

    async def read(sf, parts, now, source_hash):
        if isinstance(box[0], Exception):
            raise box[0]
        return box[0]
    monkeypatch.setattr(connections, "read_active", read)
    monkeypatch.setattr("cashflow.web.receipt_api._now", lambda: NOW)
    return box


def test_file_fills_the_form_and_nothing_is_stored(client, answer, session):
    got = client.post(URL, content=jpeg()).json()
    assert len(got.pop("source_hash")) == 64
    assert got == {"type": "out", "occurred_at": "2026-12-25T12:00", "description": "Toko A", "amount": 25_000,
                   "deduction": 1_000, "deduction_note": "admin", "printed_total": 26_000, "sender_fee": False, "notes": []}
    assert session.query(Draft).count() == session.query(Transaction).count() == 0


def test_unread_fields_are_left_to_the_owner(client, answer):
    answer[0] = Receipt(None, None, receipt.NO_DESCRIPTION, None, 0, None, None)
    got = client.post(URL, content=jpeg()).json()
    assert (got["type"], got["amount"], got["description"], got["occurred_at"]) == (None, None, "", None)
    assert len(got["notes"]) == 3 and "Nilai" in got["notes"][0] and "Pilih" in got["notes"][1] and "Waktu" in got["notes"][2]


def test_sender_fee_is_marked_for_the_form(client, answer):
    answer[0] = Receipt(None, NOW, "Transfer", 50_000, 2_500, "admin", 52_500)
    assert client.post(URL, content=jpeg()).json()["sender_fee"] is True


def test_same_file_is_recognised_after_saving(client, answer):
    got = client.post(URL, content=jpeg()).json()
    tx = {k: got[k] for k in ("type", "occurred_at", "amount", "source_hash")} | {"description": "Lain", "category_id": 1}
    assert client.post("/api/transactions", json={**tx, "amount": 7}).status_code == 201
    assert client.post(URL, content=jpeg()).json()["notes"] == ["Mungkin sudah tercatat: Lain, Rp 7"]
    assert client.post("/api/transactions", json={**tx, "source_hash": "x"}).status_code == 422


@pytest.mark.parametrize("error,status,word", [(ReadFailed("AI HTTP 500", "rahasia"), 502, "gagal dibaca"),
                                               (receipt.NotConfigured("Lengkapi di Setting"), 422, "Setting")])
def test_ai_problems_are_explained(client, answer, error, status, word):
    answer[0] = error
    r = client.post(URL, content=jpeg())
    assert r.status_code == status and word in r.json()["detail"] and "rahasia" not in r.text


def test_bad_and_big_files(client, answer):
    assert client.post(URL, content=b"bukan gambar").status_code == 422
    assert client.post(URL, content=b"").status_code == 422
    assert client.post(URL, content=b"x" * (images.MAX_BYTES + 1)).status_code == 413


def test_needs_login_and_origin(client, anon_client, answer):
    assert anon_client.post(URL, content=jpeg(), headers={"Origin": "http://testserver"}).status_code == 401
    assert client.post(URL, content=jpeg(), headers={"Origin": "http://evil.example"}).status_code == 403

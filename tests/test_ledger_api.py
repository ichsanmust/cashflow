import pytest

from cashflow import categories, ledger
from cashflow.ledger import TxInput
from cashflow.timeutil import wib_ts
from tests.conftest import NOW

BASE = {"type": "out", "occurred_at": "2026-12-25T13:20", "description": "Transfer", "amount": 10000,
        "deduction": 1000, "deduction_note": "admin", "category_id": 1}


def _post(client, **over):
    return client.post("/api/transactions", json={**BASE, **over})


def test_create_and_list(client):
    r = _post(client)
    assert r.status_code == 201
    item = r.json()
    assert item == {**BASE, "id": item["id"], "total": 11000, "category": "Living"}
    body = client.get("/api/transactions?month=2026-12").json()
    assert body == {"month": "2026-12", "totals": {"in": 0, "out": 11000, "net": -11000}, "items": [{**item, "ai": None}]}
    assert client.get("/api/transactions?month=2026-11").json()["items"] == []


def test_defaults(client, monkeypatch):
    monkeypatch.setattr("cashflow.web.ledger_api._now", lambda: NOW)
    r = client.post("/api/transactions", json={"type": "in", "occurred_at": "2026-12-01T00:00",
                                               "description": " Gaji ", "amount": 5, "category_id": 3})
    assert r.status_code == 201
    assert (r.json()["description"], r.json()["deduction"], r.json()["deduction_note"]) == ("Gaji", 0, None)
    # tanpa parameter: bulan dan tahun berjalan menurut WIB
    assert client.get("/api/transactions").json()["month"] == "2026-12"
    assert client.get("/api/summary").json()["year"] == 2026


def test_requires_login_and_origin(anon_client, client):
    for method, url in [("get", "/api/summary?year=2026"), ("get", "/api/transactions?month=2026-12"),
                        ("post", "/api/transactions"), ("put", "/api/transactions/1"),
                        ("delete", "/api/transactions/1")]:
        kwargs = {"json": BASE} if method in ("post", "put") else {}
        r = anon_client.request(method, url, headers={"Origin": "http://testserver"}, **kwargs)
        assert r.status_code == 401, (method, url)
    tx_id = _post(client).json()["id"]
    bad = {"Origin": "http://evil.example"}
    assert client.post("/api/transactions", json=BASE, headers=bad).status_code == 403
    assert client.put(f"/api/transactions/{tx_id}", json=BASE, headers=bad).status_code == 403
    assert client.delete(f"/api/transactions/{tx_id}", headers=bad).status_code == 403
    assert len(client.get("/api/transactions?month=2026-12").json()["items"]) == 1


@pytest.mark.parametrize("over, word", [
    ({"type": "in", "deduction": 10001}, "melebihi"),
    ({"amount": 0}, "lebih dari 0"),
    ({"amount": 10.5}, "bilangan bulat"),
    ({"amount": 10.0}, "bilangan bulat"),
    ({"amount": "10000"}, "bilangan bulat"),
    ({"amount": True}, "bilangan bulat"),
    ({"amount": None}, "bilangan bulat"),
    ({"amount": 10**30}, "maksimal"),
    ({"deduction": "1"}, "bilangan bulat"),
    ({"deduction": False}, "bilangan bulat"),
    ({"deduction": -1}, "negatif"),
    ({"type": "keluar"}, "Tipe"),
    ({"description": "   "}, "Keterangan"),
    ({"description": 5}, "Keterangan"),
    ({"description": "x" * 256}, "255"),
    ({"deduction_note": 5}, "potongan"),
    ({"occurred_at": "2026-12-25 13:20"}, "Waktu"),
    ({"occurred_at": "2026-12-25T13:20:30"}, "Waktu"),
    ({"occurred_at": "2026-02-30T10:00"}, "Waktu"),
    ({"occurred_at": "1999-12-31T23:59"}, "Waktu"),
    ({"occurred_at": None}, "Waktu"),
    ({"category_id": "1"}, "Kategori tidak dikenal"),
    ({"category_id": True}, "Kategori tidak dikenal"),
    ({"category_id": 1.0}, "Kategori tidak dikenal"),
    ({"category_id": 2**31}, "Kategori tidak dikenal"),
    ({"category_id": 10**30}, "Kategori tidak dikenal"),
    ({"category_id": -(10**30)}, "Kategori tidak dikenal"),
])
def test_validation_422(client, over, word):
    tx_id = _post(client).json()["id"]
    for r in (_post(client, **over), client.put(f"/api/transactions/{tx_id}", json={**BASE, **over})):
        assert r.status_code == 422, over
        assert isinstance(r.json()["detail"], str) and word in r.json()["detail"], r.json()
    assert len(client.get("/api/transactions?month=2026-12").json()["items"]) == 1


def test_bad_body_and_query_422(client):
    for r in (client.post("/api/transactions", content=b"{oops", headers={"Content-Type": "application/json"}),
              client.post("/api/transactions", json=[1]),
              *(client.get(f"/api/transactions?month={m}") for m in ("2026-13", "2026-1", "1999-12", "x", "")),
              *(client.get(f"/api/summary?year={y}") for y in ("1999", "2100", "abc", "26", ""))):
        assert r.status_code == 422, r.request.url
        assert isinstance(r.json()["detail"], str)


def test_update_delete_404(client):
    tx_id = _post(client).json()["id"]
    r = client.put(f"/api/transactions/{tx_id}", json={**BASE, "type": "in", "amount": 20000})
    assert r.status_code == 200 and r.json()["total"] == 19000
    assert client.get("/api/transactions?month=2026-12").json()["totals"] == {"in": 19000, "out": 0, "net": 19000}
    assert client.delete(f"/api/transactions/{tx_id}").status_code == 200
    assert client.get("/api/transactions?month=2026-12").json()["items"] == []
    for missing in (tx_id, "abc", "9" * 40):
        assert client.put(f"/api/transactions/{missing}", json=BASE).status_code == 404
        assert client.delete(f"/api/transactions/{missing}").status_code == 404


def test_update_keeps_seconds_when_minute_unchanged(client, session_factory):
    ts = wib_ts(__import__("datetime").datetime(2026, 12, 25, 13, 20, 42))
    with session_factory() as s:
        tx_id = ledger.create(s, ledger.TxInput("out", ts, "Struk", 500), NOW).id
        s.commit()
    body = {"type": "out", "occurred_at": "2026-12-25T13:20", "description": "Struk baru", "amount": 500}   # transaksi lama tanpa kategori
    assert client.put(f"/api/transactions/{tx_id}", json=body).status_code == 200
    with session_factory() as s:
        assert ledger.get(s, tx_id).occurred_ts == ts
    client.put(f"/api/transactions/{tx_id}", json={**body, "occurred_at": "2026-12-25T13:21"})
    with session_factory() as s:
        assert ledger.get(s, tx_id).occurred_ts == ts - 42 + 60


def test_summary(client):
    _post(client, type="in", occurred_at="2026-01-01T00:30", amount=100000, deduction=0)
    _post(client, occurred_at="2025-06-10T10:00")
    _post(client)
    body = client.get("/api/summary?year=2026").json()
    assert body["year"] == 2026 and body["years"][0] >= 2026 and 2025 in body["years"]
    assert body["totals"] == {"in": 100000, "out": 11000, "net": 89000}
    assert len(body["months"]) == 12
    assert body["months"][0] == {"month": 1, "in": 100000, "out": 0, "net": 100000, "count": 1}
    assert body["months"][11]["count"] == 1


def _old(session_factory, category_id=None):
    """Transaksi yang sudah tersimpan, tanpa lewat API."""
    ts = wib_ts(__import__("datetime").datetime(2026, 12, 25, 13, 20))
    with session_factory() as s:
        tx_id = ledger.create(s, ledger.TxInput("out", ts, "Lama", 500, category_id=category_id), NOW).id
        s.commit()
    return tx_id


def _turn_off(session_factory, category_id):
    with session_factory() as s:
        categories.change(s, category_id, active=False)
        s.commit()


def test_new_transaction_needs_a_category(client):
    for r in (_post(client, category_id=None),
              client.post("/api/transactions", json={k: v for k, v in BASE.items() if k != "category_id"})):
        assert r.status_code == 422 and r.json()["detail"] == "Kategori wajib dipilih"
    assert client.get("/api/transactions?month=2026-12").json()["items"] == []


def test_inactive_category_is_rejected_for_new(client, session_factory):
    tx_id = _post(client).json()["id"]
    _turn_off(session_factory, 2)
    for category_id in (2, 99, 0, -1):
        for r in (_post(client, category_id=category_id),
                  client.put(f"/api/transactions/{tx_id}", json={**BASE, "category_id": category_id})):
            assert r.status_code == 422, category_id
            assert r.json()["detail"] == "Kategori ini sudah tidak aktif. Pilih yang lain."
    items = client.get("/api/transactions?month=2026-12").json()["items"]
    assert [(i["id"], i["category_id"]) for i in items] == [(tx_id, 1)]


def test_old_empty_category_can_stay_empty(client, session_factory):
    tx_id = _old(session_factory)
    r = client.put(f"/api/transactions/{tx_id}", json={**BASE, "category_id": None})
    assert r.status_code == 200 and (r.json()["category_id"], r.json()["category"]) == (None, None)
    r = client.put(f"/api/transactions/{tx_id}", json={**BASE, "category_id": 2})
    assert r.status_code == 200 and (r.json()["category_id"], r.json()["category"]) == (2, "Playing")


def test_filled_category_cannot_be_emptied(client, session_factory):
    tx_id = _old(session_factory, 1)
    r = client.put(f"/api/transactions/{tx_id}", json={**BASE, "category_id": None})
    assert r.status_code == 422 and r.json()["detail"] == "Kategori wajib dipilih"
    with session_factory() as s:
        assert ledger.get(s, tx_id).category_id == 1


def test_edit_keeps_an_inactive_category(client, session_factory):
    tx_id = _old(session_factory, 2)
    _turn_off(session_factory, 2)
    r = client.put(f"/api/transactions/{tx_id}", json={**BASE, "category_id": 2})
    assert r.status_code == 200 and (r.json()["category_id"], r.json()["category"]) == (2, "Playing")


def test_category_name_in_search_and_similar(client):
    _post(client)
    found = client.post("/api/search", json={"q": "Transfer"}).json()["items"]
    same = client.post("/api/similar", json={"type": "out", "occurred_at": BASE["occurred_at"],
                                             "amount": BASE["amount"]}).json()["match"]
    assert [(i["category_id"], i["category"]) for i in (*found, same)] == [(1, "Living")] * 2


def test_summary_lists_what_was_recorded_last(client, session_factory):
    assert client.get("/api/summary").json()["latest"] == []
    with session_factory() as s:
        for i in range(7):   # yang dicatat belakangan justru bertanggal lebih lama
            ledger.create(s, TxInput("out", NOW - i * 40 * 86400, f"T{i}", 1000, category_id=2), NOW + i // 2)
        s.commit()
    for year in ("2020", "2026"):   # tidak ikut tahun yang dipilih
        got = client.get("/api/summary", params={"year": year}).json()["latest"]
        assert [t["description"] for t in got] == ["T6", "T5", "T4", "T3", "T2"]
    assert (got[0]["category"], got[0]["total"]) == ("Playing", 1000)

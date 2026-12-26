import pytest

from cashflow import ledger
from cashflow.ledger import TxInput
from conftest import NOW

URL = "/api/categories"


def _ids(body):
    return [(c["id"], c["name"], c["active"], c["count"]) for c in body["items"]]


def test_listing(client, session_factory):
    with session_factory() as s:
        ledger.create(s, TxInput("out", NOW, "Kopi", 5000, category_id=2), NOW)
        s.commit()
    r = client.get(URL)
    assert r.status_code == 200
    assert _ids(r.json()) == [(1, "Living", True, 0), (2, "Playing", True, 1), (3, "Saving", True, 0)]


@pytest.mark.parametrize("method, url", [("get", URL), ("post", URL), ("put", f"{URL}/1"), ("delete", f"{URL}/1")])
def test_needs_login(anon_client, method, url):
    r = anon_client.request(method, url, headers={"Origin": "http://testserver"})
    assert r.status_code == 401


@pytest.mark.parametrize("method, url", [("post", URL), ("put", f"{URL}/1"), ("delete", f"{URL}/1")])
def test_changes_need_a_valid_origin(client, method, url):
    r = client.request(method, url, json={"name": "Lain"}, headers={"Origin": "http://jahat.example"})
    assert r.status_code == 403
    assert [c["name"] for c in client.get(URL).json()["items"]] == ["Living", "Playing", "Saving"]


def test_add_change_delete_answer_with_the_new_list(client):
    r = client.post(URL, json={"name": "  Hobi  "})
    assert r.status_code == 201 and _ids(r.json())[-1] == (4, "Hobi", True, 0)
    r = client.put(f"{URL}/4", json={"name": "Hobby"})
    assert r.status_code == 200 and _ids(r.json())[-1] == (4, "Hobby", True, 0)
    r = client.put(f"{URL}/4", json={"active": False})
    assert r.status_code == 200 and _ids(r.json())[-1] == (4, "Hobby", False, 0)
    r = client.delete(f"{URL}/4")
    assert r.status_code == 200 and len(r.json()["items"]) == 3
    assert client.get(URL).json() == r.json()   # sudah tersimpan


@pytest.mark.parametrize("name, word", [("   ", "wajib diisi"), ("x" * 41, "maksimal 40"), ("living", "sudah ada")])
def test_bad_name_422(client, name, word):
    for r in (client.post(URL, json={"name": name}), client.put(f"{URL}/2", json={"name": name})):
        assert r.status_code == 422 and word in r.json()["detail"]


@pytest.mark.parametrize("method, url, body", [
    ("post", URL, b"{oops"), ("post", URL, b"[1]"), ("post", URL, b"{}"), ("post", URL, b'{"name": 5}'),
    ("post", URL, b'{"name": "A", "active": true}'),
    ("put", f"{URL}/1", b"{}"), ("put", f"{URL}/1", b"[]"), ("put", f"{URL}/1", b'{"name": null}'),
    ("put", f"{URL}/1", b'{"active": 0}'), ("put", f"{URL}/1", b'{"active": "false"}'),
    ("put", f"{URL}/1", b'{"name": 5}'), ("put", f"{URL}/1", b'{"nama": "A"}'),
])
def test_bad_body_is_one_sentence(client, method, url, body):
    r = client.request(method, url, content=body, headers={"Content-Type": "application/json"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str), r.json()


@pytest.mark.parametrize("category_id", ["99", "0", "-1", "abc", "9" * 40])
def test_missing_404(client, category_id):
    for r in (client.put(f"{URL}/{category_id}", json={"name": "A"}), client.delete(f"{URL}/{category_id}")):
        assert r.status_code == 404 and r.json()["detail"] == "Kategori tidak ditemukan"


def test_used_category_cannot_be_deleted_409(client, session_factory):
    with session_factory() as s:
        ledger.create(s, TxInput("out", NOW, "Kopi", 5000, category_id=1), NOW)
        s.commit()
    r = client.delete(f"{URL}/1")
    assert r.status_code == 409 and "sudah dipakai" in r.json()["detail"]
    assert len(client.get(URL).json()["items"]) == 3


def test_last_active_category_stays_409(client):
    for category_id in (1, 2):
        assert client.put(f"{URL}/{category_id}", json={"active": False}).status_code == 200
    for r in (client.put(f"{URL}/3", json={"active": False}), client.delete(f"{URL}/3")):
        assert r.status_code == 409 and "Minimal satu" in r.json()["detail"]

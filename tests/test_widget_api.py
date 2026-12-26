import time

import pytest

from cashflow import ledger
from cashflow.ledger import TxInput
from cashflow.models import Setting

URL, TOKEN = "/api/widget", "/api/widget/token"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def token(client):
    r = client.post(TOKEN)
    assert r.status_code == 201 and r.headers["cache-control"] == "no-store"
    return r.json()["token"]


def test_data_is_this_month_and_the_last_three_recorded(anon_client, session_factory, token):
    now = int(time.time())
    with session_factory() as s:
        for i, (kind, amount, cut) in enumerate([("in", 1000, 100), ("out", 200, 5), ("out", 30, 0), ("in", 7, 0)]):
            ledger.create(s, TxInput(kind, now, f"t{i}", amount, cut, "x" if cut else None), now + i)
        s.commit()
    r = anon_client.get(URL, headers=bearer(token))
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert set(body) == {"month", "day", "in", "out", "net", "prev_out", "latest"}
    assert (body["in"], body["out"], body["net"], body["prev_out"]) == (907, 235, 672, 0)
    assert body["latest"] == [{"type": "in", "description": "t3", "total": 7}, {"type": "out", "description": "t2", "total": 30},
                              {"type": "out", "description": "t1", "total": 205}]


@pytest.mark.parametrize("headers", [{}, bearer("salah"), bearer(""), {"Authorization": "Basic abc"}, bearer("tok\u00e9n").copy()])
def test_bad_token_401(anon_client, token, headers):
    headers = {k: v.encode("latin-1") for k, v in headers.items()}
    assert anon_client.get(URL, headers=headers).status_code == 401


def test_no_token_made_yet_401(anon_client):
    assert anon_client.get(URL, headers=bearer("apa saja")).status_code == 401


def test_login_cookie_does_not_open_it(client, token):
    assert client.get(URL).status_code == 401


@pytest.mark.parametrize("url", ["/api/summary", "/api/transactions", "/api/settings", TOKEN])
def test_token_opens_nothing_else(anon_client, token, url):
    assert anon_client.get(url, headers=bearer(token)).status_code == 401


def test_new_token_replaces_the_old_one_and_revoke_stops_it(client, anon_client, token):
    new = client.post(TOKEN).json()["token"]
    assert anon_client.get(URL, headers=bearer(token)).status_code == 401
    assert anon_client.get(URL, headers=bearer(new)).status_code == 200
    assert client.delete(TOKEN).json() == {"active": False, "created_at": None}
    assert anon_client.get(URL, headers=bearer(new)).status_code == 401
    assert client.delete(TOKEN).status_code == 200   # dicabut dua kali tidak apa-apa


def test_token_is_shown_once_and_stored_hashed(client, session, token):
    state = client.get(TOKEN).json()
    assert state["active"] and state["created_at"] and set(state) == {"active", "created_at"}
    assert token not in session.get(Setting, "widget_token").value
    assert token not in client.get("/api/settings").text


@pytest.mark.parametrize("method", ["get", "post", "delete"])
def test_managing_needs_login(anon_client, method):
    assert anon_client.request(method, TOKEN, headers={"Origin": "http://testserver"}).status_code == 401


@pytest.mark.parametrize("method", ["post", "delete"])
def test_managing_needs_a_valid_origin(client, anon_client, token, method):
    assert client.request(method, TOKEN, headers={"Origin": "http://jahat.example"}).status_code == 403
    assert anon_client.get(URL, headers=bearer(token)).status_code == 200

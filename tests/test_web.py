import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cashflow.auth import COOKIE_NAME
from cashflow.config import Env
from cashflow.web.app import create_app
from conftest import DB_URL, ORIGIN, PW

STATIC = Path(__file__).resolve().parent.parent / "cashflow" / "web" / "static"


def test_env_has_only_four_fields(env):
    assert set(Env.model_fields) == {"database_url", "app_host", "app_port", "cookie_secure"}
    assert env.app_port == 8003 and env.app_host == "127.0.0.1"


@pytest.mark.parametrize("url", ["sqlite:///data/app.db", "postgresql://u:p@h/db", ""])
def test_env_accepts_mysql_only(url):
    with pytest.raises(ValueError):
        Env(_env_file=None, database_url=url)


def test_env_database_url_required(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValueError):
        Env(_env_file=None)


def test_get_env_exits_with_hint_and_no_secret(monkeypatch, tmp_path):
    from cashflow import config
    monkeypatch.chdir(tmp_path)                      # no .env here
    monkeypatch.setenv("DATABASE_URL", "sqlite:///SECRET-PATH.db")
    config.get_env.cache_clear()
    try:
        with pytest.raises(SystemExit) as e:
            config.get_env()
    finally:
        config.get_env.cache_clear()
    assert "mysql+pymysql://" in str(e.value) and "SECRET" not in str(e.value)


def test_home_requires_login(anon_client):
    r = anon_client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


def test_home_after_login(client):
    r = client.get("/")
    assert r.status_code == 200 and "Cashflow" in r.text


def test_health_without_poller(anon_client):
    assert anon_client.get("/api/health").json() == {"status": "ok", "db": True}


def test_health_503_when_database_fails(env):
    def broken():
        raise RuntimeError("db down")

    r = TestClient(create_app(broken, env)).get("/api/health")
    assert r.status_code == 503 and r.json() == {"status": "degraded", "db": False}


def test_lifespan_starts_and_stops_poller(session_factory, env):
    calls = []

    class Poller:
        async def start(self):
            calls.append("start")

        async def stop(self):
            calls.append("stop")

    poller = Poller()
    app = create_app(session_factory, env, poller=poller)
    assert app.state.poller is poller and calls == []
    with TestClient(app):
        assert calls == ["start"]
    assert calls == ["start", "stop"]


def test_login_page_is_public(anon_client):
    r = anon_client.get("/login")
    assert r.status_code == 200 and "Cashflow" in r.text


def test_login_logout_and_password(anon_client):
    c = anon_client
    assert c.post("/api/login", json={"username": "owner", "password": "bad"}, headers=ORIGIN).status_code == 401
    assert c.post("/api/login", json={"username": "owner", "password": PW}, headers=ORIGIN).status_code == 200
    assert COOKIE_NAME in c.cookies
    new = "another-long-pass"
    assert c.post("/api/password", json={"old": "bad", "new": new}, headers=ORIGIN).status_code == 400
    assert c.post("/api/password", json={"old": PW, "new": "short"}, headers=ORIGIN).status_code == 422
    assert c.post("/api/password", json={"old": PW, "new": new}, headers=ORIGIN).status_code == 200
    assert c.get("/").status_code == 200
    assert c.post("/api/logout", json={}, headers=ORIGIN).status_code == 200
    assert c.get("/").status_code == 303


def test_login_rejects_foreign_origin(anon_client):
    r = anon_client.post("/api/login", json={"username": "owner", "password": PW},
                         headers={"Origin": "http://evil.example"})
    assert r.status_code == 403


def test_security_headers_on_pages_and_api(anon_client):
    for path in ("/login", "/api/health", "/static/app.css"):
        r = anon_client.get(path)
        assert r.status_code == 200
        h = r.headers
        assert h["x-frame-options"] == "DENY"
        assert h["x-content-type-options"] == "nosniff"
        assert h["referrer-policy"] == "same-origin"
        csp = h["content-security-policy"]
        assert "frame-ancestors 'none'" in csp and "script-src 'self'" in csp
        assert "connect-src 'self';" in csp and "ws:" not in csp and "wss:" not in csp
        assert "strict-transport-security" not in h      # COOKIE_SECURE=false: plain HTTP


def test_hsts_only_with_cookie_secure(session_factory):
    env = Env(_env_file=None, cookie_secure=True, database_url=DB_URL)
    c = TestClient(create_app(session_factory, env), base_url="http://testserver")
    assert c.get("/login").headers["strict-transport-security"] == "max-age=31536000"


def test_login_page_has_no_inline_script():
    html = (STATIC / "login.html").read_text()
    assert '<script type="module" src="/static/login.js"></script>' in html
    assert html.count("<script") == 1


def test_login_ip_limit_returns_429_before_password_check(anon_client, session):
    c = anon_client
    for _ in range(4):
        assert c.post("/api/login", json={"username": "owner", "password": "bad"}, headers=ORIGIN).status_code == 401
    r = c.post("/api/login", json={"username": "owner", "password": PW}, headers=ORIGIN)
    assert r.status_code == 429 and "alamat ini" in r.json()["detail"]
    from cashflow.models import User
    assert session.query(User).one().locked_until is None   # account itself not locked


def test_password_change_counts_toward_ip_limit(client):
    new = "another-long-pass"
    for _ in range(4):
        assert client.post("/api/password", json={"old": "bad", "new": new}).status_code == 400
    assert client.post("/api/password", json={"old": PW, "new": new}).status_code == 429


def test_successful_login_clears_ip_failures(anon_client):
    c = anon_client
    bad = {"username": "owner", "password": "bad"}
    for _ in range(3):
        c.post("/api/login", json=bad, headers=ORIGIN)
    assert c.post("/api/login", json={"username": "owner", "password": PW}, headers=ORIGIN).status_code == 200
    for _ in range(3):
        assert c.post("/api/login", json=bad, headers=ORIGIN).status_code == 401


def test_client_ip_groups_ipv6_by_64():
    from types import SimpleNamespace
    from cashflow.web.api import _client_ip

    def ip(h):
        return _client_ip(SimpleNamespace(client=SimpleNamespace(host=h)))

    assert ip("2001:db8:1:2:aaaa::1") == ip("2001:db8:1:2:ffff::9") == "2001:db8:1:2::/64"
    assert ip("2001:db8:1:3::1") != ip("2001:db8:1:2::1")
    assert ip("203.0.113.7") == "203.0.113.7"
    assert ip("::ffff:203.0.113.7") == "203.0.113.7"
    assert ip("testclient") == "testclient"


def test_app_css_braces_balance():
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "app.css").read_text(), flags=re.S)
    depth = 0
    for ch in css:
        depth += {"{": 1, "}": -1}.get(ch, 0)
        assert depth >= 0, "ada '}' tanpa pasangan"
    assert depth == 0, f"{depth} blok belum ditutup"


def test_static_files_are_revalidated(client):
    assert client.get("/static/shell.js").headers["cache-control"] == "no-cache"

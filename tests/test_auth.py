import pytest
from fastapi import Depends, FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.pool import StaticPool

from cashflow import auth
from cashflow.auth import (COOKIE_NAME, LoginFailed, LoginLocked, change_password, check_origin,
                           hash_password, login, logout, require_user, set_password,
                           user_for_token, verify_password)
from cashflow.db import init_db, make_engine, make_session_factory
from cashflow.models import User, UserSession
from conftest import NOW

PW = "correct-horse-battery"


def test_hash_roundtrip_and_format():
    h = hash_password(PW)
    algo, iters, salt, digest = h.split("$")
    assert (algo, iters) == ("pbkdf2_sha256", "390000")
    assert h != hash_password(PW)  # random salt
    assert verify_password(PW, h)
    assert not verify_password("wrong-password-x", h)
    assert not verify_password(PW, "garbage")


def test_set_password_min_length_and_replace(session):
    with pytest.raises(ValueError):
        set_password(session, "owner", "short", NOW)
    set_password(session, "owner", PW, NOW)
    token = login(session, "owner", PW, NOW)
    set_password(session, "owner", "another-password-1", NOW)
    assert user_for_token(session, token, NOW) is None
    assert session.query(User).count() == 1


def test_login_lockout_after_five_failures(session):
    set_password(session, "owner", PW, NOW)
    for _ in range(5):
        with pytest.raises(LoginFailed):
            login(session, "owner", "wrong-password-x", NOW)
    user = session.scalar(select(User))
    assert user.locked_until == NOW + 300
    with pytest.raises(LoginLocked):
        login(session, "owner", PW, NOW + 10)  # even the right password
    assert login(session, "owner", PW, NOW + 301)  # lock expired
    assert user.failed_count == 0


def test_unknown_user_same_error(session):
    with pytest.raises(LoginFailed):
        login(session, "nobody", PW, NOW)


def test_session_expiry(session):
    set_password(session, "owner", PW, NOW)
    token = login(session, "owner", PW, NOW)
    assert user_for_token(session, token, NOW + 7 * 86400 - 1).username == "owner"
    assert user_for_token(session, token, NOW + 7 * 86400) is None
    assert user_for_token(session, "nope", NOW) is None
    assert user_for_token(session, None, NOW) is None


def test_concurrent_wrong_guesses_lock_out(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    engine = make_engine(f"sqlite:///{tmp_path}/c.db", connect_args={"timeout": 30})
    init_db(engine)
    session_factory = make_session_factory(engine)
    with session_factory() as s:
        set_password(s, "owner", PW, NOW)

    def attempt(_):
        with session_factory() as s:
            try:
                login(s, "owner", "wrong-password-x", NOW)
            except (LoginFailed, LoginLocked) as e:
                return type(e)

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(attempt, range(8)))
    assert results.count(LoginFailed) == 5 and results.count(LoginLocked) == 3
    with session_factory() as s:
        user = s.scalar(select(User))
        assert user.failed_count >= 5 and user.locked_until == NOW + 300


def test_token_stored_hashed_and_expired_purged(session):
    import hashlib
    set_password(session, "owner", PW, NOW)
    old = login(session, "owner", PW, NOW)
    token = login(session, "owner", PW, NOW + 8 * 86400)
    rows = session.scalars(select(UserSession)).all()
    assert [r.token for r in rows] == [hashlib.sha256(token.encode()).hexdigest()]
    assert token not in rows[0].token and len(rows[0].token) == 64
    assert user_for_token(session, old, NOW) is None


def test_change_password_detached_user(session_factory):
    with session_factory() as s:
        set_password(s, "owner", PW, NOW)
        token = login(s, "owner", PW, NOW)
        user = user_for_token(s, token, NOW)
    # `user` is detached now (its session closed), as returned by require_user
    with session_factory() as s:
        change_password(s, user, PW, "new-password-123", NOW, token)
    with session_factory() as s:
        assert login(s, "owner", "new-password-123", NOW)
        with pytest.raises(LoginFailed):
            login(s, "owner", PW, NOW)


def test_logout_deletes_session(session):
    set_password(session, "owner", PW, NOW)
    token = login(session, "owner", PW, NOW)
    logout(session, token)
    assert user_for_token(session, token, NOW) is None


def test_change_password_revokes_other_sessions(session):
    set_password(session, "owner", PW, NOW)
    t1 = login(session, "owner", PW, NOW)
    t2 = login(session, "owner", PW, NOW)
    user = user_for_token(session, t1, NOW)
    with pytest.raises(LoginFailed):
        change_password(session, user, "wrong-old-password", "new-password-123", NOW, t1)
    with pytest.raises(ValueError):
        change_password(session, user, PW, "short", NOW, t1)
    change_password(session, user, PW, "new-password-123", NOW, t1)
    assert user_for_token(session, t1, NOW) is not None
    assert user_for_token(session, t2, NOW) is None
    assert session.query(UserSession).count() == 1
    assert verify_password("new-password-123", user.password_hash)


@pytest.fixture
def client():
    # sync endpoints run in a threadpool, so the shared SQLite connection must allow it
    engine = make_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    init_db(engine)
    session_factory = make_session_factory(engine)
    app = FastAPI()
    app.state.session_factory = session_factory

    @app.get("/api/me")
    def me(user=Depends(require_user)):
        return {"user": user.username}

    @app.get("/")
    def page(user=Depends(require_user)):
        return HTMLResponse("ok")

    @app.post("/api/act", dependencies=[Depends(require_user), Depends(check_origin)])
    def act():
        return {"done": True}

    @app.post("/api/login")
    def do_login(body: dict, dep=Depends(check_origin)):
        with session_factory() as s:
            token = login(s, body["username"], body["password"], NOW_REAL())
        resp = JSONResponse({"ok": True})
        auth.set_session_cookie(resp, token, secure=False)
        return resp

    with session_factory() as s:
        set_password(s, "owner", PW, 0)
    return TestClient(app, base_url="http://testserver", follow_redirects=False)


def NOW_REAL():
    import time
    return int(time.time())


def _login(client):
    r = client.post("/api/login", json={"username": "owner", "password": PW},
                    headers={"Origin": "http://testserver"})
    assert r.status_code == 200
    return r


def test_requires_session(client):
    assert client.get("/api/me").status_code == 401
    r = client.get("/")
    assert r.status_code == 303 and r.headers["location"] == "/login"
    client.cookies.set(COOKIE_NAME, "forged")
    assert client.get("/api/me").status_code == 401
    client.cookies.clear()
    r = _login(client)
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "secure" not in cookie
    assert client.get("/api/me").json() == {"user": "owner"}
    assert client.get("/").status_code == 200


def test_post_rejects_foreign_origin(client):
    _login(client)
    ok = {"Origin": "http://testserver"}
    assert client.post("/api/act", headers=ok).status_code == 200
    assert client.post("/api/act", headers={"Origin": "http://evil.example"}).status_code == 403
    assert client.post("/api/act", headers={"Origin": "null"}).status_code == 403
    assert client.post("/api/act", headers={"Origin": "http://testserver:8080"}).status_code == 403
    # Referer fallback when Origin is absent
    assert client.post("/api/act", headers={"Referer": "http://testserver/settings"}).status_code == 200
    assert client.post("/api/act", headers={"Referer": "http://evil.example/x"}).status_code == 403
    # neither header -> reject
    assert client.post("/api/act").status_code == 403
    # safe methods are not checked
    assert client.get("/api/me").status_code == 200


def test_cookie_secure_flag():
    from fastapi import Response
    r = Response()
    auth.set_session_cookie(r, "t", secure=True)
    assert "secure" in r.headers["set-cookie"].lower()


def test_cli_set_password(monkeypatch, tmp_path, capsys):
    from cashflow import cli
    url = f"sqlite:///{tmp_path}/cli.db"
    monkeypatch.setattr(cli, "get_env", lambda: type("E", (), {"database_url": url})())
    pws = iter([PW, PW])
    monkeypatch.setattr(cli.getpass, "getpass", lambda prompt="": next(pws))
    assert cli.main(["set-password", "--username", "owner"]) == 0
    pws = iter([PW, "different-password"])
    assert cli.main(["set-password", "--username", "owner"]) == 1
    e = make_engine(url)
    with make_session_factory(e)() as s:
        assert login(s, "owner", PW, NOW_REAL())
    e.dispose()


def test_old_failures_expire_after_window(session):
    set_password(session, "owner", PW, NOW)
    for i in range(4):
        with pytest.raises(LoginFailed):
            login(session, "owner", "wrong-password-x", NOW + i)
    # quiet for a full window: the count restarts, so one more miss does not lock
    with pytest.raises(LoginFailed):
        login(session, "owner", "wrong-password-x", NOW + 3 + 300)
    user = session.scalar(select(User))
    assert user.failed_count == 1 and user.locked_until is None


def test_ip_limiter_blocks_then_expires():
    from cashflow.auth import IpLimiter
    lim = IpLimiter()
    for i in range(4):
        assert not lim.blocked("1.2.3.4", NOW + i)
        lim.fail("1.2.3.4", NOW + i)
    assert lim.blocked("1.2.3.4", NOW + 3)
    assert lim.blocked("1.2.3.4", NOW + 3 + 299)
    assert not lim.blocked("9.9.9.9", NOW + 3)          # other IPs unaffected
    assert not lim.blocked("1.2.3.4", NOW + 3 + 300)    # window over
    lim.fail("1.2.3.4", NOW + 3 + 300)
    assert not lim.blocked("1.2.3.4", NOW + 3 + 300)    # counting from 1 again
    lim.clear("1.2.3.4")
    assert lim._seen == {}


def test_single_ip_can_never_lock_the_account(session):
    """IP limit (4) and account limit (5) share the window: a lone attacker hits the IP wall first."""
    from cashflow.auth import IpLimiter
    set_password(session, "owner", PW, NOW)
    lim, ip = IpLimiter(), "6.6.6.6"
    t = NOW
    for _ in range(40):                      # keep trying, as fast as the limiter allows
        if lim.blocked(ip, t):
            t += 1
            continue
        with pytest.raises(LoginFailed):
            login(session, "owner", "wrong-password-x", t)
        lim.fail(ip, t)
    user = session.scalar(select(User))
    assert user.locked_until is None
    assert login(session, "owner", PW, t)     # the owner still gets in


def test_parallel_bad_logins_from_one_ip_cannot_lock_account(tmp_path):
    """Reviewer case: 8 simultaneous wrong guesses from one IP all pass an outside check; the check
    inside the login lock must stop them at 4."""
    from concurrent.futures import ThreadPoolExecutor
    from cashflow.auth import IpLimiter, IpLocked
    from cashflow.db import init_db, make_engine, make_session_factory
    engine = make_engine(f"sqlite:///{tmp_path / 'p.db'}", connect_args={"check_same_thread": False})
    init_db(engine)
    sf = make_session_factory(engine)
    with sf() as s:
        set_password(s, "owner", PW, NOW)
    lim = IpLimiter()

    def attempt(_):
        with sf() as s:
            try:
                login(s, "owner", "wrong-password-x", NOW, limiter=lim, ip="6.6.6.6")
            except (LoginFailed, IpLocked) as e:
                return type(e).__name__

    with ThreadPoolExecutor(8) as ex:
        results = list(ex.map(attempt, range(8)))
    assert results.count("LoginFailed") == 4 and results.count("IpLocked") == 4
    with sf() as s:
        user = s.scalar(select(User))
        assert user.failed_count == 4 and user.locked_until is None


def test_cookie_name_is_unique():
    assert auth.COOKIE_NAME == "cashflow_session"

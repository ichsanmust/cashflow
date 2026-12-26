import pytest
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool

from cashflow import categories, secret_box
from cashflow.auth import set_password
from cashflow.config import Env
from cashflow.db import init_db, make_engine, make_session_factory
from cashflow.models import Category
from cashflow.web.app import create_app

NOW = 1798178400  # 25 Des 2026 13:00 WIB
PW = "correct-horse-battery"
ORIGIN = {"Origin": "http://testserver"}
DB_URL = "mysql+pymysql://u:DBPASS-SECRET@h/db"  # tidak pernah disambungkan


@pytest.fixture(autouse=True)
def secret_key_file(tmp_path, monkeypatch):
    """Kunci enkripsi test tidak boleh menyentuh data/secret.key."""
    path = tmp_path / "secret.key"
    monkeypatch.setattr(secret_box, "KEY_FILE", path)
    return path


@pytest.fixture
def session_factory():
    # sync endpoints run in a threadpool, so the shared SQLite connection must allow it
    engine = make_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    init_db(engine)
    sf = make_session_factory(engine)
    with sf() as s:   # di database asli diisi oleh migrasi
        s.add_all(Category(id=i, name=name, active=True) for i, name in enumerate(categories.DEFAULTS, 1))
        s.commit()
    return sf


@pytest.fixture
def session(session_factory):
    s = session_factory()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture
def env():
    return Env(_env_file=None, database_url=DB_URL)


@pytest.fixture
def app(session_factory, env):
    with session_factory() as s:
        set_password(s, "owner", PW, NOW)
    return create_app(session_factory, env)


def _client(app):
    return TestClient(app, base_url="http://testserver", follow_redirects=False)


@pytest.fixture
def anon_client(app):
    return _client(app)


@pytest.fixture
def client(app):
    """Sudah login dan selalu mengirim Origin yang sah."""
    c = _client(app)
    c.headers.update(ORIGIN)
    r = c.post("/api/login", json={"username": "owner", "password": PW})
    assert r.status_code == 200
    return c

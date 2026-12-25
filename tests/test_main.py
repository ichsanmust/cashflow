import cashflow.__main__ as main_module
from cashflow.__main__ import startup_warnings
from cashflow.auth import set_password
from conftest import NOW


def test_warns_on_missing_user(session):
    w = startup_warnings(session)
    assert len(w) == 1 and "user" in w[0]
    set_password(session, "owner", "correct-horse-battery", NOW)
    assert startup_warnings(session) == []


def test_main_runs_uvicorn_single_worker_on_8003(monkeypatch, env):
    seen = {}
    monkeypatch.setattr(main_module.uvicorn, "run", lambda app, **kw: seen.update(kw))
    monkeypatch.setattr(main_module, "get_env", lambda: env)
    monkeypatch.setattr(main_module, "build_app", lambda env: object())
    main_module.main()
    assert seen["workers"] == 1 and seen["port"] == 8003 and seen["host"] == "127.0.0.1"

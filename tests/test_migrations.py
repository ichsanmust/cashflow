import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import BigInteger, Float, create_engine, inspect, text

import cashflow.models  # noqa: F401
from cashflow.db import Base, run_migrations

TABLES = {"settings", "bot_state", "users", "user_sessions", "transactions", "drafts", "ai_connections", "ai_usage", "categories"}
ROOT = Path(__file__).resolve().parent.parent


def test_migration_matches_models(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    run_migrations(url)
    insp = inspect(create_engine(url))
    assert set(Base.metadata.tables) == TABLES
    assert set(insp.get_table_names()) - {"alembic_version"} == TABLES
    for name, table in Base.metadata.tables.items():
        cols = {c["name"]: c["nullable"] for c in insp.get_columns(name)}
        assert cols == {c.name: c.nullable for c in table.columns}, name
    run_migrations(url)  # idempotent


def test_categories_are_added_to_existing_data(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0008")
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("INSERT INTO transactions (id, tx_type, occurred_ts, description, amount, deduction, created_ts, updated_ts) "
                       "VALUES (7, 'out', 1, 'kopi', 5000, 0, 1, 1)"))
    for _ in range(2):
        command.upgrade(cfg, "head")
        with engine.connect() as c:
            assert c.execute(text("SELECT id, description, category_id FROM transactions")).all() == [(7, "kopi", None)]
            assert c.execute(text("SELECT id, name, active FROM categories")).all() == [
                (1, "Living", 1), (2, "Playing", 1), (3, "Saving", 1)]
        command.downgrade(cfg, "0008")


def test_column_types_bigint_for_times():
    for table in Base.metadata.tables.values():
        for c in table.columns:
            assert type(c.type) is not Float, f"{table.name}.{c.name} is single-precision"
            if c.name == "ts" or c.name.endswith("_ts") or c.name == "locked_until":
                assert isinstance(c.type, BigInteger), f"{table.name}.{c.name}"
    src = (ROOT / "migrations" / "versions" / "0001_initial.py").read_text()
    assert "created_ts', sa.BigInteger()" in src and "last_failed_ts', sa.BigInteger()" in src


@pytest.mark.parametrize("missing", [None, "ai_api_key"])
def test_old_ai_setting_becomes_the_first_connection(tmp_path, missing):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "0004")
    old = {"ai_kind": "openai", "ai_base_url": "https://nano-gpt.com/api/v1/chat/completions", "ai_model": "google/gemma",
           "ai_api_key": "TERENKRIPSI", "telegram_chat_id": "5"}
    old.pop(missing, None)
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(text("INSERT INTO settings VALUES (:k, :v)"), [{"k": k, "v": json.dumps(v)} for k, v in old.items()])
    run_migrations(url)
    with engine.connect() as c:
        rows = c.execute(text("SELECT id, name, kind, base_url, model, thinking, api_key_enc FROM ai_connections")).all()
        settings = dict(c.execute(text("SELECT `key`, value FROM settings")).all())
    if missing:
        assert rows == [] and settings == {"telegram_chat_id": '"5"'}
    else:
        assert rows == [(1, "NanoGPT - gemma", "openai", old["ai_base_url"], "google/gemma", "auto", "TERENKRIPSI")]
        assert settings == {"telegram_chat_id": '"5"', "ai_connection_id": "1"}
        command.downgrade(cfg, "0004")   # koneksi yang dipakai kembali ke bentuk lama
        with engine.connect() as c:
            back = dict(c.execute(text("SELECT `key`, value FROM settings")).all())
        assert {k: json.loads(v) for k, v in back.items()} == old

from pathlib import Path

from sqlalchemy import BigInteger, Float, create_engine, inspect

import cashflow.models  # noqa: F401
from cashflow.db import Base, run_migrations

TABLES = {"settings", "bot_state", "users", "user_sessions", "transactions", "drafts"}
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


def test_column_types_bigint_for_times():
    for table in Base.metadata.tables.values():
        for c in table.columns:
            assert type(c.type) is not Float, f"{table.name}.{c.name} is single-precision"
            if c.name == "ts" or c.name.endswith("_ts") or c.name == "locked_until":
                assert isinstance(c.type, BigInteger), f"{table.name}.{c.name}"
    src = (ROOT / "migrations" / "versions" / "0001_initial.py").read_text()
    assert "created_ts', sa.BigInteger()" in src and "last_failed_ts', sa.BigInteger()" in src

from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


# database sedang tidak bisa dihubungi: layak dicoba lagi
DB_DOWN = (OperationalError, InterfaceError, PoolTimeout)


class Base(DeclarativeBase):
    pass


def make_engine(url: str, **kwargs):
    """The app itself only gets MySQL URLs (cashflow.config); tests pass in-memory SQLite."""
    # hide_parameters: error database masuk log, isinya bisa chat id atau data transaksi
    return create_engine(url, future=True, pool_pre_ping=not url.startswith("sqlite"), hide_parameters=True, **kwargs)


def make_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


def init_db(engine) -> None:
    """Tests/dev only: create_all."""
    import cashflow.models  # noqa: F401

    Base.metadata.create_all(engine)


def run_migrations(url: str) -> None:
    """alembic upgrade head."""
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parent.parent
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")

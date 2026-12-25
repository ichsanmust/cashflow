import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


# database sedang tidak bisa dihubungi: layak dicoba lagi
DB_DOWN = (OperationalError, InterfaceError, PoolTimeout)


# MySQL yang menggantung dianggap mati setelah sekian detik, bukan ditunggu selamanya
_MYSQL = {"pool_timeout": 10, "connect_args": {"connect_timeout": 5, "read_timeout": 10, "write_timeout": 10}}
# Satu thread: akses database dari event loop tetap berurutan, dan database yang macet tidak menahan web dan bot.
_THREAD = ThreadPoolExecutor(max_workers=1, thread_name_prefix="db")


class Base(DeclarativeBase):
    pass


def make_engine(url: str, **kwargs):
    """The app itself only gets MySQL URLs (cashflow.config); tests pass in-memory SQLite."""
    if url.startswith("mysql"):
        kwargs = {**_MYSQL, **kwargs}
    # hide_parameters: error database masuk log, isinya bisa chat id atau data transaksi
    return create_engine(url, future=True, pool_pre_ping=not url.startswith("sqlite"), hide_parameters=True, **kwargs)


def make_session_factory(engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)


async def run_db(session_factory, fn):
    """fn(session) di thread database, untuk kode async. Pembatalan menunggu fn selesai, supaya tidak ada perubahan
    yang masih berjalan setelah pemanggilnya berhenti."""
    def work():
        with session_factory() as s:
            return fn(s)
    job = asyncio.get_running_loop().run_in_executor(_THREAD, work)
    try:
        return await asyncio.shield(job)
    except asyncio.CancelledError:
        await asyncio.wait([job])
        if not job.cancelled():
            job.exception()   # sudah tidak ada yang menunggu hasilnya
        raise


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

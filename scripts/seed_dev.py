"""Dev/test only: create the local test login in the database from .env (DATABASE_URL).

    .venv/bin/python scripts/seed_dev.py

Never use these credentials on a VPS or any shared server; there use
`python -m cashflow.cli set-password --username <name>` with a real password."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cashflow.auth import set_password  # noqa: E402
from cashflow.config import get_env  # noqa: E402
from cashflow.db import make_engine, make_session_factory, run_migrations  # noqa: E402

DEV_USERNAME = "dev"
DEV_PASSWORD = "dev-cashflow-2026"   # local test value only


def main() -> int:
    env = get_env()
    if env.cookie_secure:   # HTTPS = a server; this password is public in the repo
        raise SystemExit("ditolak: COOKIE_SECURE=true berarti server; pakai python -m cashflow.cli set-password")
    url = env.database_url
    run_migrations(url)
    engine = make_engine(url)
    try:
        with make_session_factory(engine)() as s:
            set_password(s, DEV_USERNAME, DEV_PASSWORD, int(time.time()))
    finally:
        engine.dispose()
    print(f"user lokal '{DEV_USERNAME}' siap (password ada di scripts/seed_dev.py)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""python -m cashflow: migrate, assemble the components, serve the web app (one worker)."""
import logging

import uvicorn
from fastapi import FastAPI
from sqlalchemy.orm import Session

from cashflow.bot.poller import Poller
from cashflow.config import Env, get_env
from cashflow.db import make_engine, make_session_factory, run_migrations
from cashflow.models import User
from cashflow.sheets.sync import SheetSync
from cashflow.web.app import create_app

log = logging.getLogger("cashflow")


def startup_warnings(s: Session) -> list[str]:
    """Configuration gaps worth a log line at startup. Never names secret values."""
    out = []
    if s.query(User).count() == 0:
        out.append("belum ada user login: jalankan python -m cashflow.cli set-password --username <nama>")
    return out


def build_app(env: Env) -> FastAPI:
    run_migrations(env.database_url)
    sf = make_session_factory(make_engine(env.database_url))
    with sf() as s:
        for msg in startup_warnings(s):
            log.warning(msg)
    return create_app(sf, env, Poller(sf), SheetSync(sf))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    env = get_env()
    app = build_app(env)
    uvicorn.run(app, host=env.app_host, port=env.app_port, workers=1, proxy_headers=True,
                forwarded_allow_ips="127.0.0.1")


if __name__ == "__main__":
    main()

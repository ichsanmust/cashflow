from functools import lru_cache

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MYSQL_PREFIX = "mysql+pymysql://"
EXAMPLE_URL = "mysql+pymysql://user:password@127.0.0.1:3306/cashflow"


class Env(BaseSettings):
    """Only the four values that must exist before the database is reachable.
    Token, chat id and API key live in the settings table (Setting page), never here.
    The app runs on MySQL only: DATABASE_URL is required and must be a mysql+pymysql:// URL."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    app_host: str = "127.0.0.1"
    app_port: int = 8003
    cookie_secure: bool = False

    @field_validator("database_url")
    @classmethod
    def _mysql_only(cls, v: str) -> str:
        v = v.strip()
        if not v.startswith(MYSQL_PREFIX):
            raise ValueError(f"harus URL MySQL ({MYSQL_PREFIX}...)")
        return v


@lru_cache
def get_env() -> Env:
    try:
        return Env()
    except ValidationError:
        # never echo the value: it holds the database password
        raise SystemExit(f"DATABASE_URL di .env wajib diisi dengan URL MySQL, contoh: {EXAMPLE_URL}") from None

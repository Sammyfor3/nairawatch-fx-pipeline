"""Database access. Credentials come ONLY from environment variables (.env)."""
from __future__ import annotations

import os
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import URL

from .. import config


def _require(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Environment variable {name} is not set (see .env.example)")
    return value


@lru_cache(maxsize=1)
def get_engine():
    url = URL.create(
        drivername="postgresql+psycopg2",
        username=_require("NAIRAWATCH_DB_USER"),
        password=_require("NAIRAWATCH_DB_PASSWORD"),
        host=os.getenv("NAIRAWATCH_DB_HOST", "localhost"),
        port=int(os.getenv("NAIRAWATCH_DB_PORT", "5432")),
        database=_require("NAIRAWATCH_DB_NAME"),
    )
    return create_engine(url, pool_pre_ping=True)


def ensure_schema(engine) -> None:
    """Apply schema.sql (all CREATE ... IF NOT EXISTS) so the load task also works on
    a database volume that was created before the schema existed."""
    sql = config.schema_path().read_text(encoding="utf-8")
    # Use the raw DBAPI cursor: it runs a multi-statement script with no parameter
    # handling. (SQLAlchemy 1.4's exec_driver_sql passes an empty dict to psycopg2
    # and fails with "dict is not a sequence".)
    raw = engine.raw_connection()
    try:
        with raw.cursor() as cur:
            cur.execute(sql)
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()

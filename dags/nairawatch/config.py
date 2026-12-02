"""Central configuration. Every setting comes from environment variables
(see .env.example) so no credential or path is ever hard-coded."""
from __future__ import annotations

import os
from datetime import date, timedelta
from pathlib import Path

# --- Business constants -----------------------------------------------------
CURRENCIES: tuple[str, ...] = ("usd", "gbp", "eur", "cny")  # base currencies we pay in
QUOTE_CURRENCY = "ngn"                                      # we want NGN per 1 unit of base
HISTORY_DAYS = 60                                           # history window (days before as_of)

SOURCE_FAWAZ = "fawazahmed0"
SOURCE_ERAPI = "exchangerate-api"

# --- Cleaning thresholds (tunable without code changes) ---------------------
JUMP_THRESHOLD = float(os.getenv("JUMP_THRESHOLD_PCT", "10")) / 100.0
FILL_LIMIT_DAYS = int(os.getenv("FILL_LIMIT_DAYS", "5"))

# --- HTTP behaviour ----------------------------------------------------------
HTTP_CONNECT_TIMEOUT = float(os.getenv("HTTP_CONNECT_TIMEOUT", "5"))
HTTP_READ_TIMEOUT = float(os.getenv("HTTP_READ_TIMEOUT", "20"))
HTTP_RETRIES = int(os.getenv("HTTP_RETRIES", "3"))
HTTP_BACKOFF = float(os.getenv("HTTP_BACKOFF_SECONDS", "1.0"))
MAX_WORKERS = int(os.getenv("INGEST_MAX_WORKERS", "8"))


def data_dir() -> Path:
    return Path(os.getenv("DATA_DIR", "data"))


def bronze_dir() -> Path:
    return data_dir() / "bronze"


def silver_dir() -> Path:
    return data_dir() / "silver"


def schema_path() -> Path:
    return Path(os.getenv("SCHEMA_PATH", "schema.sql"))


def history_dates(as_of: date) -> list[date]:
    """The 60 closed days before `as_of` (as_of-60 ... as_of-1), oldest first.
    `as_of` itself comes from the second API."""
    return [as_of - timedelta(days=n) for n in range(HISTORY_DAYS, 0, -1)]


def parse_date(value: str | date) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value)[:10])

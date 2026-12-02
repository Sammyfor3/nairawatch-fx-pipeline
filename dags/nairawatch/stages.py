"""The four pipeline stages as plain functions. The Airflow DAG and the CLI both call
these, so the logic is identical whether it runs in Airflow or on a laptop.

Each stage takes `as_of` (YYYY-MM-DD) and returns a small JSON-safe dict (goes to XCom)."""
from __future__ import annotations

from . import config
from .cleaning.silver import run_clean
from .ingestion.pipeline import run_ingest


def ingest(as_of: str) -> dict:
    """BRONZE: raw API responses -> data/bronze/ (untouched)."""
    return run_ingest(config.parse_date(as_of), config.bronze_dir())


def clean(as_of: str) -> dict:
    """SILVER: Bronze -> cleaned CSV + cleaning report in data/silver/."""
    return run_clean(config.parse_date(as_of), config.bronze_dir(), config.silver_dir())


def load(as_of: str) -> dict:
    """Bronze -> raw_rates and Silver -> daily_rates in PostgreSQL (UPSERT)."""
    from .loading.db import ensure_schema, get_engine
    from .loading.loaders import load_daily_rates, load_raw_rates
    d, engine = config.parse_date(as_of), get_engine()
    ensure_schema(engine)
    return {"as_of": d.isoformat(),
            "raw_rates_upserted": load_raw_rates(engine, config.bronze_dir(), d),
            "daily_rates_upserted": load_daily_rates(engine, config.silver_dir(), d)}


def summary(as_of: str) -> dict:
    """GOLD: refresh fx_summary from daily_rates."""
    from .gold.summary import build_fx_summary
    from .loading.db import get_engine
    d = config.parse_date(as_of)
    return {"as_of": d.isoformat(), "fx_summary_rows": build_fx_summary(get_engine(), d)}


STAGES = {"ingest": ingest, "clean": clean, "load": load, "summary": summary}

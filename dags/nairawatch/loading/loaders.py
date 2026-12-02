"""Load Bronze and Silver into PostgreSQL with UPSERTs (INSERT ... ON CONFLICT DO UPDATE).
Each load is one transaction and keyed by the table's primary key, so running the same
day twice updates the same rows instead of creating duplicates."""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd
from sqlalchemy import text

from .. import config
from ..ingestion.bronze_store import raw_path

log = logging.getLogger(__name__)

UPSERT_RAW = text("""
    INSERT INTO raw_rates (source, rate_date, base_currency, payload, bronze_path, fetched_at)
    VALUES (:source, :rate_date, :base_currency, CAST(:payload AS JSONB), :bronze_path, :fetched_at)
    ON CONFLICT (source, rate_date, base_currency) DO UPDATE SET
        payload = EXCLUDED.payload, bronze_path = EXCLUDED.bronze_path,
        fetched_at = EXCLUDED.fetched_at, loaded_at = now()
""")

UPSERT_DAILY = text("""
    INSERT INTO daily_rates (rate_date, currency, ngn_per_unit, reported_rate, source,
                             is_filled, fill_method, is_flagged, flag_reason)
    VALUES (:rate_date, :currency, :ngn_per_unit, :reported_rate, :source,
            :is_filled, :fill_method, :is_flagged, :flag_reason)
    ON CONFLICT (rate_date, currency) DO UPDATE SET
        ngn_per_unit = EXCLUDED.ngn_per_unit, reported_rate = EXCLUDED.reported_rate,
        source = EXCLUDED.source, is_filled = EXCLUDED.is_filled,
        fill_method = EXCLUDED.fill_method, is_flagged = EXCLUDED.is_flagged,
        flag_reason = EXCLUDED.flag_reason, loaded_at = now()
""")


def _raw_records(bronze_root: Path, as_of: date) -> list[dict]:
    wanted = [(config.SOURCE_FAWAZ, d, b) for d in config.history_dates(as_of) for b in config.CURRENCIES]
    wanted.append((config.SOURCE_ERAPI, as_of, "usd"))
    records = []
    for source, d, base in wanted:
        path = raw_path(bronze_root, source, d, base)
        if not path.exists():
            continue
        text_payload = path.read_text(encoding="utf-8")
        json.loads(text_payload)  # must be valid JSON before it enters JSONB
        records.append({
            "source": source, "rate_date": d, "base_currency": base.upper(),
            "payload": text_payload, "bronze_path": str(path),
            "fetched_at": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)})
    return records


def load_raw_rates(engine, bronze_root: Path, as_of: date) -> int:
    records = _raw_records(bronze_root, as_of)
    with engine.begin() as conn:
        if records:
            conn.execute(UPSERT_RAW, records)
    return len(records)


def _daily_records(csv_path: Path) -> list[dict]:
    df = pd.read_csv(csv_path, parse_dates=["rate_date"])
    df["rate_date"] = df["rate_date"].dt.date
    df = df.astype(object).where(df.notna(), None)  # NaN -> NULL
    for col in ("is_filled", "is_flagged"):
        df[col] = df[col].astype(bool)
    return df.to_dict("records")


def load_daily_rates(engine, silver_root: Path, as_of: date) -> int:
    csv_path = silver_root / f"daily_rates_{as_of.isoformat()}.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"{csv_path} not found - did the clean task run?")
    records = _daily_records(csv_path)
    with engine.begin() as conn:
        conn.execute(UPSERT_DAILY, records)
    return len(records)

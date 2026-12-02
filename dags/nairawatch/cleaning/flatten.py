"""Silver step 1: flatten raw Bronze JSON into one row per (date, currency).

Output columns: rate_date, currency, reported_rate, source
`reported_rate` is exactly what the API implies, in NGN per 1 unit of currency.
"""
from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

import pandas as pd

from .. import config
from ..ingestion.bronze_store import raw_path

log = logging.getLogger(__name__)
COLUMNS = ["rate_date", "currency", "reported_rate", "source"]


def _num(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def flatten_history(bronze_root: Path, as_of: date) -> tuple[pd.DataFrame, dict]:
    rows, stats = [], {"files_read": 0, "unreadable_files": 0, "date_mismatch": 0}
    for d in config.history_dates(as_of):
        for base in config.CURRENCIES:
            path = raw_path(bronze_root, config.SOURCE_FAWAZ, d, base)
            if not path.exists():
                continue  # a day the API did not have -> handled by the missing-day rule
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                rate = _num(payload[base].get(config.QUOTE_CURRENCY))
            except (ValueError, KeyError, AttributeError, TypeError) as exc:
                log.warning("Unreadable raw file %s: %r", path, exc)
                stats["unreadable_files"] += 1
                continue
            stats["files_read"] += 1
            payload_date = str(payload.get("date", d.isoformat()))[:10]
            if payload_date != d.isoformat():
                stats["date_mismatch"] += 1  # trust the date the API says the rate is for
            rows.append((payload_date, base, rate, config.SOURCE_FAWAZ))
    return pd.DataFrame(rows, columns=COLUMNS), stats


def flatten_today(bronze_root: Path, as_of: date) -> pd.DataFrame:
    """ExchangeRate-API only quotes USD as base. NGN per 1 GBP = NGN_per_USD / GBP_per_USD
    (a cross rate); for USD it is simply the NGN rate."""
    path = raw_path(bronze_root, config.SOURCE_ERAPI, as_of, "usd")
    if not path.exists():
        return pd.DataFrame(columns=COLUMNS)
    rates = json.loads(path.read_text(encoding="utf-8")).get("rates", {})
    ngn_per_usd = _num(rates.get(config.QUOTE_CURRENCY.upper()))
    rows = []
    for base in config.CURRENCIES:
        if base == "usd":
            value = ngn_per_usd
        else:
            per_usd = _num(rates.get(base.upper()))
            value = ngn_per_usd / per_usd if per_usd and per_usd == per_usd else float("nan")
        rows.append((as_of.isoformat(), base, value, config.SOURCE_ERAPI))
    return pd.DataFrame(rows, columns=COLUMNS)


def flatten_bronze(bronze_root: Path, as_of: date) -> tuple[pd.DataFrame, dict]:
    hist, stats = flatten_history(bronze_root, as_of)
    today = flatten_today(bronze_root, as_of)
    stats["today_rows"] = len(today)
    frames = [f for f in (hist, today) if not f.empty]
    out = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    return out, stats

"""Bronze ingestion: fetch 60 days x 4 currencies + today's rate, keep raw files."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

import requests

from .. import config
from . import bronze_store, exchangerate_api, fawazahmed0
from .http import build_session

log = logging.getLogger(__name__)


def run_ingest(as_of: date, bronze_root: Path, session: requests.Session | None = None) -> dict:
    """Idempotent: a raw file that already exists is never re-downloaded or
    modified, so re-running the same day cannot change Bronze."""
    session = session or build_session()
    jobs = [(d, b) for d in config.history_dates(as_of) for b in config.CURRENCIES]
    summary = {"as_of": as_of.isoformat(), "requested": len(jobs), "downloaded": 0,
               "already_present": 0, "failed": 0, "failed_dates": []}

    todo = []
    for d, base in jobs:
        path = bronze_store.raw_path(bronze_root, config.SOURCE_FAWAZ, d, base)
        if path.exists() and path.stat().st_size > 0:
            summary["already_present"] += 1
        else:
            todo.append((d, base, path))

    def work(job):
        d, base, path = job
        result = fawazahmed0.fetch_rate_file(session, d, base)
        if result.ok:
            bronze_store.write_raw(path, result.content)
        return result

    with ThreadPoolExecutor(max_workers=config.MAX_WORKERS) as pool:
        for result in pool.map(work, todo):
            if result.ok:
                summary["downloaded"] += 1
            else:
                summary["failed"] += 1
                summary["failed_dates"].append(f"{result.rate_date.isoformat()}:{result.base}")
                log.warning("FAILED %s %s: %s", result.rate_date, result.base, result.error)
                bronze_store.log_failure(bronze_root, {
                    "source": config.SOURCE_FAWAZ, "rate_date": result.rate_date.isoformat(),
                    "base": result.base, "error": result.error})

    if todo and summary["failed"] == len(jobs):
        raise RuntimeError("Every history request failed - the API looks unreachable. "
                           "Failing so Airflow retries.")

    summary["today"] = _ingest_today(as_of, bronze_root, session)
    log.info("Ingest summary: %s", summary)
    return summary


def _ingest_today(as_of: date, bronze_root: Path, session: requests.Session) -> str:
    path = bronze_store.raw_path(bronze_root, config.SOURCE_ERAPI, as_of, "usd")
    if path.exists() and path.stat().st_size > 0:
        return "already_present"
    if as_of != datetime.now(timezone.utc).date():
        # 'latest' only describes the real today, so we never mislabel it on backfills.
        log.warning("as_of %s is not today (UTC): skipping the latest-rate API.", as_of)
        return "skipped_backfill"
    bronze_store.write_raw(path, exchangerate_api.fetch_latest(session))  # raises on failure
    return "downloaded"

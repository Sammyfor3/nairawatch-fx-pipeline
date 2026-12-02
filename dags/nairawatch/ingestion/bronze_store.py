"""Bronze layer storage: raw files exactly as received, plus a failure log.

Layout:
  data/bronze/fawazahmed0/<YYYY-MM-DD>/<base>.json
  data/bronze/exchangerate-api/<YYYY-MM-DD>/usd.json
  data/bronze/_logs/failed_fetches.jsonl
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path


def raw_path(root: Path, source: str, rate_date: date, base: str) -> Path:
    return root / source / rate_date.isoformat() / f"{base}.json"


def write_raw(path: Path, content: bytes) -> None:
    """Atomic write: a crash can never leave a half-written raw file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def log_failure(root: Path, record: dict) -> None:
    log_dir = root / "_logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    record = {"logged_at": datetime.now(timezone.utc).isoformat(), **record}
    with (log_dir / "failed_fetches.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")

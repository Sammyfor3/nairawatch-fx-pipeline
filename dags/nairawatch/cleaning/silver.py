"""Silver orchestration: Bronze files -> cleaned daily_rates CSV + cleaning report."""
from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path

import pandas as pd

from .. import config
from . import rules
from .flatten import flatten_bronze

log = logging.getLogger(__name__)


def clean_rates(raw: pd.DataFrame, as_of: date) -> tuple[pd.DataFrame, dict]:
    """Pure function (no I/O): apply rules R1-R8 in order and report what each did."""
    report: dict = {}
    df, r = rules.standardise(raw);                                   report["R1_standardise"] = r
    df, r = rules.deduplicate(df);                                    report["R2_deduplicate"] = r
    df, r = rules.mark_invalid(df);                                   report["R3_invalid_rate"] = r
    df, r = rules.complete_calendar(df, pd.Timestamp(as_of));         report["R4_complete_calendar"] = r
    df, r = rules.replace_spikes(df, config.JUMP_THRESHOLD);          report["R5_spike"] = r
    df, r = rules.fill_gaps(df, config.FILL_LIMIT_DAYS);              report["R6_fill_gaps"] = r
    df, r = rules.flag_jumps(df, config.JUMP_THRESHOLD);              report["R7_suspect_jump"] = r
    df, r = rules.finalise(df);                                       report["R8_finalise"] = r
    return df, report


def run_clean(as_of: date, bronze_root: Path, silver_root: Path) -> dict:
    raw, flatten_stats = flatten_bronze(bronze_root, as_of)
    if raw.empty:
        raise RuntimeError("Bronze has no readable rates - nothing to clean.")
    clean, report = clean_rates(raw, as_of)

    silver_root.mkdir(parents=True, exist_ok=True)
    csv_path = silver_root / f"daily_rates_{as_of.isoformat()}.csv"
    clean.to_csv(csv_path, index=False)

    expected = len(config.CURRENCIES) * (config.HISTORY_DAYS + 1)
    full_report = {
        "as_of": as_of.isoformat(), "thresholds": {"jump_pct": config.JUMP_THRESHOLD * 100,
                                                    "fill_limit_days": config.FILL_LIMIT_DAYS},
        "flatten": flatten_stats, "rules_applied": report, "rule_definitions": rules.RULES,
        "rows_expected": expected, "rows_written": len(clean),
        "rows_per_currency": clean.groupby("currency").size().to_dict(),
    }
    (silver_root / f"cleaning_report_{as_of.isoformat()}.json").write_text(
        json.dumps(full_report, indent=2, default=str), encoding="utf-8")
    log.info("Silver: %s rows (expected %s). Report: %s", len(clean), expected, report)
    return {"as_of": as_of.isoformat(), "csv": str(csv_path), "rows_written": len(clean),
            "rows_expected": expected}

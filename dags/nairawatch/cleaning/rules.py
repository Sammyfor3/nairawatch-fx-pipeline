"""Silver step 2: the cleaning rules. Each rule is one small, testable function.

RULES below is the single source of truth: it is written into the cleaning report
JSON on every run and mirrored in docs/cleaning_rules.md and the README.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import config

SOURCE_PRIORITY = {config.SOURCE_FAWAZ: 0, config.SOURCE_ERAPI: 1}

RULES = {
    "R1_standardise": "Currency codes -> trimmed UPPERCASE; dates -> calendar dates (time stripped); "
                      "rates -> numeric. Rows with an unparseable date or a currency we do not pay in are dropped.",
    "R2_deduplicate": "One row per (date, currency). If a pair appears twice, keep the fawazahmed0 row "
                      "(the consistent source for closed days) over the live ExchangeRate-API row.",
    "R3_invalid_rate": "A rate that is missing, NaN, zero or negative is impossible for an exchange rate. "
                       "It is set to null, flagged 'invalid_rate', then handled by the fill rule.",
    "R4_complete_calendar": "Re-index every currency to every calendar day from as_of-60 to as_of, so "
                            "missing days become explicit empty rows instead of silent gaps.",
    "R5_spike": "A rate that jumps more than the threshold away from BOTH its neighbours while those "
                "neighbours agree with each other is a one-day data error. Set to null, flagged "
                "'spike_replaced', then filled.",
    "R6_fill_gaps": "Fill empty days with the last known rate (forward fill) only when the gap is at most "
                    "FILL_LIMIT_DAYS long. Longer gaps, and gaps at the start of the window, are NOT invented: "
                    "those days are left out. Filled rows carry is_filled=true, fill_method='ffill'.",
    "R7_suspect_jump": "A day-over-day move bigger than the threshold that is NOT an isolated spike may be "
                       "real (devaluation) or bad data. The row is kept but flagged 'suspect_jump'.",
    "R8_finalise": "Round to 6 decimals, keep the original value in reported_rate for audit, "
                   "sort by currency and date, and enforce rate > 0.",
}

FINAL_COLUMNS = ["rate_date", "currency", "ngn_per_unit", "reported_rate", "source",
                 "is_filled", "fill_method", "is_flagged", "flag_reason"]


def _add_flag(df: pd.DataFrame, mask: pd.Series, reason: str) -> None:
    cur = df.loc[mask, "flag_reason"]
    df.loc[mask, "flag_reason"] = np.where(cur == "", reason, cur + ";" + reason)


def standardise(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    out = df.copy()
    out["currency"] = out["currency"].astype(str).str.strip().str.upper()
    out["rate_date"] = pd.to_datetime(out["rate_date"], errors="coerce").dt.normalize()
    out["reported_rate"] = pd.to_numeric(out["reported_rate"], errors="coerce")
    bad_date = int(out["rate_date"].isna().sum())
    out = out.dropna(subset=["rate_date"])
    allowed = {c.upper() for c in config.CURRENCIES}
    unknown = int((~out["currency"].isin(allowed)).sum())
    out = out[out["currency"].isin(allowed)]
    return out, {"dropped_bad_date": bad_date, "dropped_unknown_currency": unknown}


def deduplicate(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    out = df.assign(_prio=df["source"].map(SOURCE_PRIORITY).fillna(9))
    out = out.sort_values(["rate_date", "currency", "_prio"])
    deduped = out.drop_duplicates(["rate_date", "currency"], keep="first").drop(columns="_prio")
    return deduped, {"duplicates_dropped": len(df) - len(deduped)}


def mark_invalid(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    out = df.copy()
    rep = out["reported_rate"]
    invalid = ~np.isfinite(rep) | (rep <= 0)
    out["rate"] = rep.where(~invalid)
    out["flag_reason"] = ""
    _add_flag(out, invalid, "invalid_rate")
    return out, {"invalid_rates": int(invalid.sum())}


def complete_calendar(df: pd.DataFrame, as_of_ts: pd.Timestamp) -> tuple[pd.DataFrame, dict]:
    days = pd.date_range(as_of_ts - pd.Timedelta(days=config.HISTORY_DAYS), as_of_ts, freq="D")
    currencies = sorted(c.upper() for c in config.CURRENCIES)
    idx = pd.MultiIndex.from_product([currencies, days], names=["currency", "rate_date"])
    base = df.set_index(["currency", "rate_date"])
    full = base.reindex(idx).reset_index()
    full["flag_reason"] = full["flag_reason"].fillna("")
    missing = int(full["reported_rate"].isna().sum() - df["reported_rate"].isna().sum())
    return full, {"missing_days_found": missing, "calendar_days": len(days)}


def replace_spikes(df: pd.DataFrame, jump: float) -> tuple[pd.DataFrame, dict]:
    out = df.sort_values(["currency", "rate_date"]).reset_index(drop=True)
    total = 0
    for _, grp in out.groupby("currency"):
        s = grp["rate"]
        prev, nxt = s.ffill().shift(1), s.bfill().shift(-1)
        spike = (s.notna() & prev.notna() & nxt.notna()
                 & ((s / prev - 1).abs() > jump) & ((s / nxt - 1).abs() > jump)
                 & ((nxt / prev - 1).abs() <= jump))
        idx = spike[spike].index
        out.loc[idx, "rate"] = np.nan
        _add_flag(out, out.index.isin(idx), "spike_replaced")
        total += len(idx)
    return out, {"spikes_replaced": total}


def fill_gaps(df: pd.DataFrame, limit: int) -> tuple[pd.DataFrame, dict]:
    out = df.sort_values(["currency", "rate_date"]).reset_index(drop=True)
    out["is_filled"] = False
    out["fill_method"] = ""
    left_out = 0
    for _, grp in out.groupby("currency"):
        na = grp["rate"].isna()
        run_id = (na != na.shift()).cumsum()
        run_len = na.groupby(run_id).transform("sum")
        has_prev = grp["rate"].ffill().notna()
        fillable = na & (run_len <= limit) & has_prev
        out.loc[grp.index[fillable], "rate"] = grp["rate"].ffill()[fillable]
        out.loc[grp.index[fillable], "is_filled"] = True
        out.loc[grp.index[fillable], "fill_method"] = "ffill"
        left_out += int((na & ~fillable).sum())
    out["source"] = out.groupby("currency")["source"].ffill()  # filled days inherit the source
    out = out[out["rate"].notna()].copy()
    return out, {"days_filled": int(out["is_filled"].sum()), "days_left_out_unfillable": left_out}


def flag_jumps(df: pd.DataFrame, jump: float) -> tuple[pd.DataFrame, dict]:
    out = df.sort_values(["currency", "rate_date"]).reset_index(drop=True)
    pct = out.groupby("currency")["rate"].pct_change()
    suspect = (pct.abs() > jump) & ~out["is_filled"]
    _add_flag(out, suspect, "suspect_jump")
    return out, {"suspect_jumps": int(suspect.sum())}


def finalise(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    out = df.copy()
    out["ngn_per_unit"] = out["rate"].round(6)
    out["reported_rate"] = out["reported_rate"].where(np.isfinite(out["reported_rate"])).round(6)
    out = out[out["ngn_per_unit"] > 0]
    out["is_flagged"] = out["flag_reason"] != ""
    out["flag_reason"] = out["flag_reason"].mask(out["flag_reason"] == "")
    out["fill_method"] = out["fill_method"].mask(out["fill_method"] == "")
    out["rate_date"] = out["rate_date"].dt.date
    out = out.sort_values(["currency", "rate_date"]).reset_index(drop=True)
    return out[FINAL_COLUMNS], {"final_rows": len(out)}

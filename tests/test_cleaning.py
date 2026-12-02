from datetime import timedelta

import pandas as pd

from nairawatch import config
from nairawatch.cleaning.flatten import flatten_bronze
from nairawatch.cleaning.silver import clean_rates, run_clean


def _clean(bronze, as_of):
    raw, _ = flatten_bronze(bronze, as_of)
    return clean_rates(raw, as_of)


def row(df, cur, d):
    return df[(df.currency == cur) & (df.rate_date == d)].iloc[0]


def test_flatten_cross_rate_for_today(bronze, as_of):
    raw, _ = flatten_bronze(bronze, as_of)
    today = raw[raw.rate_date == as_of.isoformat()].set_index("currency")["reported_rate"]
    assert today["usd"] == 1500.0
    assert round(today["gbp"], 2) == round(1500 / 0.8, 2)   # NGN per GBP via USD cross rate
    assert round(today["cny"], 2) == round(1500 / 7.2, 2)


def test_full_calendar_and_unique_key(bronze, as_of):
    df, _ = _clean(bronze, as_of)
    assert not df.duplicated(["rate_date", "currency"]).any()
    assert set(df.currency) == {"USD", "GBP", "EUR", "CNY"}
    assert (df.ngn_per_unit > 0).all()
    assert len(df) == 4 * 61                       # every gap here is fillable


def test_missing_day_is_forward_filled(bronze, as_of):
    df, rep = _clean(bronze, as_of)
    gap_day = (as_of - timedelta(days=30))
    r = row(df, "USD", gap_day)
    prev = row(df, "USD", gap_day - timedelta(days=1))
    assert r.is_filled and r.fill_method == "ffill"
    assert r.ngn_per_unit == prev.ngn_per_unit
    assert rep["R6_fill_gaps"]["days_filled"] >= 1 + 3 + 3  # usd gap, gbp gap, bad eur x2, spike...


def test_three_day_gap_filled(bronze, as_of):
    df, _ = _clean(bronze, as_of)
    for n in (20, 19, 18):
        assert row(df, "GBP", as_of - timedelta(days=n)).is_filled


def test_zero_and_negative_rates_flagged_and_replaced(bronze, as_of):
    df, _ = _clean(bronze, as_of)
    for n in (10, 11):
        r = row(df, "EUR", as_of - timedelta(days=n))
        assert r.is_flagged and "invalid_rate" in r.flag_reason
        assert r.ngn_per_unit > 0 and r.is_filled
    assert row(df, "EUR", as_of - timedelta(days=10)).reported_rate == 0


def test_null_ngn_in_payload_treated_as_invalid(bronze, as_of):
    r = row(_clean(bronze, as_of)[0], "USD", as_of - timedelta(days=5))
    assert "invalid_rate" in r.flag_reason and r.is_filled


def test_isolated_spike_replaced(bronze, as_of):
    df, rep = _clean(bronze, as_of)
    r = row(df, "CNY", as_of - timedelta(days=15))
    assert "spike_replaced" in r.flag_reason and r.is_filled
    assert r.ngn_per_unit < 300          # back to ~200, not the 3x spike
    assert rep["R5_spike"]["spikes_replaced"] == 1


def test_real_level_shift_is_flagged_not_removed(bronze, as_of):
    """Today's USD rate (1500) vs yesterday (~1507) is fine; make a permanent +20% shift."""
    raw, _ = flatten_bronze(bronze, as_of)
    shift = pd.to_datetime(raw.rate_date) >= pd.Timestamp(as_of - timedelta(days=3))
    raw.loc[shift & (raw.currency == "gbp"), "reported_rate"] *= 1.2
    df, rep = clean_rates(raw, as_of)
    r = row(df, "GBP", as_of - timedelta(days=3))
    assert "suspect_jump" in r.flag_reason and not r.is_filled
    assert rep["R5_spike"]["spikes_replaced"] == 1  # only the planted CNY spike


def test_long_gap_not_invented(bronze, as_of):
    raw, _ = flatten_bronze(bronze, as_of)
    drop = (raw.currency == "cny") & (pd.to_datetime(raw.rate_date).between(
        pd.Timestamp(as_of - timedelta(days=40)), pd.Timestamp(as_of - timedelta(days=30))))
    df, rep = clean_rates(raw[~drop], as_of)
    assert rep["R6_fill_gaps"]["days_left_out_unfillable"] >= 11
    assert df[(df.currency == "CNY")].rate_date.between(
        as_of - timedelta(days=40), as_of - timedelta(days=30)).sum() == 0


def test_duplicates_prefer_history_source(bronze, as_of):
    raw, _ = flatten_bronze(bronze, as_of)
    dup = raw[raw.rate_date == (as_of - timedelta(days=1)).isoformat()].copy()
    dup["source"] = config.SOURCE_ERAPI
    dup["reported_rate"] = 1.0
    df, rep = clean_rates(pd.concat([raw, dup]), as_of)
    assert rep["R2_deduplicate"]["duplicates_dropped"] == 4
    assert (df[df.rate_date == as_of - timedelta(days=1)].source == config.SOURCE_FAWAZ).all()


def test_messy_codes_and_types_standardised(as_of):
    raw = pd.DataFrame({"rate_date": ["2026-11-28", "bad-date", "2026-11-27"],
                        "currency": [" usd ", "usd", "xyz"],
                        "reported_rate": ["1450.5", 1, 2], "source": [config.SOURCE_FAWAZ] * 3})
    df, rep = clean_rates(raw, as_of)
    assert rep["R1_standardise"] == {"dropped_bad_date": 1, "dropped_unknown_currency": 1}
    assert list(df.currency.unique()) == ["USD"]


def test_run_clean_is_idempotent_and_writes_report(bronze, as_of, tmp_path):
    silver = tmp_path / "silver"
    a = run_clean(as_of, bronze, silver)
    first = (silver / f"daily_rates_{as_of}.csv").read_text()
    b = run_clean(as_of, bronze, silver)
    assert a == b and first == (silver / f"daily_rates_{as_of}.csv").read_text()
    assert (silver / f"cleaning_report_{as_of}.json").exists()

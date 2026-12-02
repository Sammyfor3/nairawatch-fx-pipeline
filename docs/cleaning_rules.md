# Cleaning rules (Silver layer)

Every rule the pipeline applies when turning Bronze (raw API files) into `daily_rates`.
The same rules live in code as `RULES` in `dags/nairawatch/cleaning/rules.py`, and every run writes
`data/silver/cleaning_report_<date>.json` with **how many rows each rule touched**.

Thresholds are environment variables (`JUMP_THRESHOLD_PCT=10`, `FILL_LIMIT_DAYS=5`).

| # | Rule | What it does | Why |
|---|------|--------------|-----|
| **R1** | Standardise | Currency codes trimmed and UPPERCASED (`usd` → `USD`). Dates parsed to calendar dates (time removed). Rates converted to numbers. Rows with an unparseable date, or a currency we do not pay in, are dropped and counted. | One spelling and one type per column, so joins, keys and `GROUP BY` behave. |
| **R2** | Deduplicate | Exactly one row per `(date, currency)`. If two sources report the same pair, keep **fawazahmed0** over ExchangeRate-API. | Matches the table's unique key. The history API is the consistent source for closed days; the live API is only authoritative for *today*. |
| **R3** | Invalid rate | A rate that is **missing, NaN, zero or negative** is impossible. It is set to null, flagged `invalid_rate`, and passed to R6. The original value is kept in `reported_rate` for audit. | A zero or negative FX rate would poison every average and percentage. We keep the evidence instead of silently deleting it. |
| **R4** | Complete calendar | Every currency is re-indexed to every calendar day from `as_of − 60` to `as_of`. Missing days become explicit empty rows. | Gaps are visible, countable and fixable, instead of silently shortening a moving average. |
| **R5** | Isolated spike | A rate is a spike when it differs by more than 10% from **both** neighbours *and* the two neighbours agree with each other (within 10%). It is set to null, flagged `spike_replaced`, and passed to R6. | A one-day blip that instantly reverts is a data error. A permanent move is not (see R7). |
| **R6** | Fill gaps | Forward-fill (last known rate) **only if the gap is ≤ 5 days**. Filled rows get `is_filled = true`, `fill_method = 'ffill'`, and inherit the source of the rate they copy. Longer gaps, and gaps at the very start of the window (nothing to copy), are **left out**, not invented. | See "Why forward-fill" below. |
| **R7** | Suspect jump | A day-over-day move of more than 10% that was *not* removed by R5 is **kept** but flagged `suspect_jump`. | The naira has had genuine step devaluations. Deleting them would hide the exact risk Finance cares about, so we flag for a human. |
| **R8** | Finalise | Round to 6 decimals, enforce `ngn_per_unit > 0`, sort, and write the fixed column set. | Matches `NUMERIC(18,6)` and the `CHECK` constraint in `schema.sql`. |

## Other decisions

**Today's rate and cross rates.** ExchangeRate-API only quotes USD as base. NGN per 1 GBP/EUR/CNY is
computed as `NGN_per_USD ÷ units_of_currency_per_USD`. USD uses the NGN rate directly.

**Why forward-fill (and not interpolation).**
Forward-fill uses only information available on that day (no look-ahead), invents no trend, and is easy to explain
to Finance: "no new quote, so the last known rate stands". Linear interpolation would draw a smooth, believable
line through days we know nothing about. The cost: filled days show a 0% move, which would understate volatility.
So **every analysis query that measures movement or recommends a day excludes `is_filled` rows** (best/worst day,
>2% days, volatility). Filled rows stay in the series so a "7-day" average still spans 7 calendar days.

**Why 5 days.** Weekend plus a long weekend is 3–4 days. Beyond about a week, "the last known rate" is no longer
a defensible estimate for a volatile currency.

**Spike versus level shift.** The R5 neighbour test is what separates "bad data" from "the market moved":
a spike reverts, a shift does not.

**Known limitations.** Two consecutive bad days are not detected as a spike (R5 needs one clean neighbour on each side);
they would be caught by R7 as a jump and flagged. The 10% threshold is a judgement call, which is why it is configurable.

## Data-quality guarantees in `daily_rates`

- Primary key `(rate_date, currency)`: no duplicates.
- `ngn_per_unit > 0` enforced by a `CHECK` constraint.
- `currency` restricted to USD / GBP / EUR / CNY.
- Every row says whether it was filled (`is_filled`) and whether it looks suspicious (`is_flagged`, `flag_reason`).

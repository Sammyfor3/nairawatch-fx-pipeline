-- =============================================================================
-- NairaWatch: buying-timing analysis (PostgreSQL)
-- Source: daily_rates (Silver). All rates are NGN per 1 unit of the currency, so
--   LOWER rate  = naira is stronger = CHEAPER to buy that currency.
-- Window used everywhere: the full pipeline window = 60 days of history + today
--   (rate_date >= latest date - 60).
-- is_filled = TRUE rows are carried-forward values, not real observations. They are
--   kept in the series (so a "7-day" average really spans 7 calendar days) but are
--   excluded wherever a result would otherwise be built on an invented number
--   (best/worst day, daily moves, volatility).
-- Run:  psql -h localhost -p 5433 -U <user> -d <db> -f analysis.sql
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 0. Sanity check (not one of the five questions): row counts and data quality
-- -----------------------------------------------------------------------------
SELECT currency,
       COUNT(*)                          AS days_loaded,
       MIN(rate_date)                    AS first_day,
       MAX(rate_date)                    AS last_day,
       COUNT(*) FILTER (WHERE is_filled)  AS filled_days,
       COUNT(*) FILTER (WHERE is_flagged) AS flagged_days
FROM daily_rates
GROUP BY currency
ORDER BY currency;


-- -----------------------------------------------------------------------------
-- Q1. How did each currency move against the naira, week by week, over the last 60 days?
--     Weeks start on Monday. The first and last week may be partial (see days_in_week).
-- -----------------------------------------------------------------------------
WITH win AS (
    SELECT currency, rate_date, ngn_per_unit AS rate,
           CAST(date_trunc('week', rate_date) AS DATE) AS week_start
    FROM daily_rates
    WHERE rate_date >= (SELECT MAX(rate_date) FROM daily_rates) - 60
),
weekly AS (
    SELECT currency, week_start,
           MIN(rate_date)                               AS first_day,
           MAX(rate_date)                               AS last_day,
           COUNT(*)                                     AS days_in_week,
           ROUND(AVG(rate), 2)                          AS avg_rate,
           (ARRAY_AGG(rate ORDER BY rate_date ASC))[1]  AS open_rate,
           (ARRAY_AGG(rate ORDER BY rate_date DESC))[1] AS close_rate
    FROM win
    GROUP BY currency, week_start
)
SELECT currency, week_start, first_day, last_day, days_in_week,
       open_rate, close_rate, avg_rate,
       ROUND(close_rate - open_rate, 2)                         AS change_within_week,
       ROUND(100.0 * (close_rate / open_rate - 1), 2)           AS pct_change_within_week,
       ROUND(100.0 * (close_rate
             / LAG(close_rate) OVER (PARTITION BY currency ORDER BY week_start) - 1), 2)
                                                                AS pct_change_vs_prev_week_close,
       CASE WHEN close_rate > open_rate THEN 'NAIRA WEAKER (costlier)'
            WHEN close_rate < open_rate THEN 'NAIRA STRONGER (cheaper)'
            ELSE 'FLAT' END                                     AS direction
FROM weekly
ORDER BY currency, week_start;


-- -----------------------------------------------------------------------------
-- Q2. Best (lowest) and worst (highest) day to buy each currency.
--     Real observations only; ties go to the most recent day.
-- -----------------------------------------------------------------------------
WITH win AS (
    SELECT currency, rate_date, ngn_per_unit AS rate
    FROM daily_rates
    WHERE rate_date >= (SELECT MAX(rate_date) FROM daily_rates) - 60
      AND NOT is_filled
),
ranked AS (
    SELECT currency, rate_date, rate,
           ROW_NUMBER() OVER (PARTITION BY currency ORDER BY rate ASC,  rate_date DESC) AS rn_best,
           ROW_NUMBER() OVER (PARTITION BY currency ORDER BY rate DESC, rate_date DESC) AS rn_worst
    FROM win
)
SELECT currency,
       MAX(rate_date) FILTER (WHERE rn_best  = 1) AS best_day_to_buy,
       MAX(rate)      FILTER (WHERE rn_best  = 1) AS lowest_rate,
       MAX(rate_date) FILTER (WHERE rn_worst = 1) AS worst_day_to_buy,
       MAX(rate)      FILTER (WHERE rn_worst = 1) AS highest_rate,
       MAX(rate) FILTER (WHERE rn_worst = 1) - MAX(rate) FILTER (WHERE rn_best = 1)
                                                  AS spread_ngn,
       ROUND(100.0 * (MAX(rate) FILTER (WHERE rn_worst = 1)
                    / MAX(rate) FILTER (WHERE rn_best  = 1) - 1), 2)
                                                  AS spread_pct
FROM ranked
GROUP BY currency
ORDER BY currency;


-- -----------------------------------------------------------------------------
-- Q3a. 7-day moving average per currency, and is today's rate ABOVE or BELOW it?
--      ABOVE = today is costlier than its recent average (not a cheap day to buy).
--      Only days with a full 7-day window are shown.
-- -----------------------------------------------------------------------------
WITH ma AS (
    SELECT currency, rate_date, ngn_per_unit AS rate,
           AVG(ngn_per_unit) OVER w AS ma_7d,
           COUNT(*)          OVER w AS days_in_window
    FROM daily_rates
    WINDOW w AS (PARTITION BY currency ORDER BY rate_date
                 ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
)
SELECT DISTINCT ON (currency)
       currency, rate_date AS as_of_day, rate AS todays_rate,
       ROUND(ma_7d, 2)                         AS ma_7d,
       ROUND(rate - ma_7d, 2)                  AS diff_ngn,
       ROUND(100.0 * (rate / ma_7d - 1), 2)    AS diff_pct,
       CASE WHEN rate > ma_7d THEN 'ABOVE'
            WHEN rate < ma_7d THEN 'BELOW' ELSE 'AT' END AS vs_moving_average
FROM ma
WHERE days_in_window = 7
ORDER BY currency, rate_date DESC;

-- Q3b. The full 7-day moving-average series (for charting)
WITH ma AS (
    SELECT currency, rate_date, ngn_per_unit AS rate,
           AVG(ngn_per_unit) OVER w AS ma_7d,
           COUNT(*)          OVER w AS days_in_window
    FROM daily_rates
    WINDOW w AS (PARTITION BY currency ORDER BY rate_date
                 ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
)
SELECT currency, rate_date, rate, ROUND(ma_7d, 2) AS ma_7d,
       CASE WHEN rate > ma_7d THEN 'ABOVE' WHEN rate < ma_7d THEN 'BELOW' ELSE 'AT' END AS vs_ma
FROM ma
WHERE days_in_window = 7
ORDER BY currency, rate_date;


-- -----------------------------------------------------------------------------
-- Q4. Which days had a daily move larger than 2 percent, and for which currencies?
--     The move compares each real day with the previous day in the series.
-- -----------------------------------------------------------------------------
WITH moves AS (
    SELECT currency, rate_date, ngn_per_unit AS rate, is_filled,
           LAG(ngn_per_unit) OVER w AS prev_rate,
           100.0 * (ngn_per_unit / LAG(ngn_per_unit) OVER w - 1) AS pct
    FROM daily_rates
    WINDOW w AS (PARTITION BY currency ORDER BY rate_date)
)
SELECT rate_date, currency, prev_rate, rate AS rate_today,
       ROUND(pct, 2) AS pct_change,
       CASE WHEN pct > 0 THEN 'NAIRA WEAKER' ELSE 'NAIRA STRONGER' END AS direction
FROM moves
WHERE NOT is_filled
  AND ABS(pct) > 2
  AND rate_date >= (SELECT MAX(rate_date) FROM daily_rates) - 60
ORDER BY rate_date, currency;

-- Q4 (count per currency)
WITH moves AS (
    SELECT currency, rate_date, is_filled,
           100.0 * (ngn_per_unit / LAG(ngn_per_unit) OVER w - 1) AS pct
    FROM daily_rates
    WINDOW w AS (PARTITION BY currency ORDER BY rate_date)
)
SELECT currency, COUNT(*) AS days_over_2pct
FROM moves
WHERE NOT is_filled AND ABS(pct) > 2
  AND rate_date >= (SELECT MAX(rate_date) FROM daily_rates) - 60
GROUP BY currency
ORDER BY days_over_2pct DESC, currency;


-- -----------------------------------------------------------------------------
-- Q5. Which currency has been the most volatile over the period?
--     Volatility = standard deviation of the daily percentage change (real days only),
--     so currencies with very different price levels are comparable.
-- -----------------------------------------------------------------------------
WITH moves AS (
    SELECT currency, rate_date, is_filled,
           100.0 * (ngn_per_unit / LAG(ngn_per_unit) OVER w - 1) AS pct
    FROM daily_rates
    WINDOW w AS (PARTITION BY currency ORDER BY rate_date)
),
stats AS (
    SELECT currency,
           COUNT(*)                                AS daily_moves,
           ROUND(STDDEV_SAMP(pct), 4)              AS volatility_pct,
           ROUND(AVG(ABS(pct)), 4)                 AS avg_abs_move_pct,
           ROUND(MAX(ABS(pct)), 4)                 AS largest_move_pct,
           COUNT(*) FILTER (WHERE ABS(pct) > 2)    AS days_over_2pct
    FROM moves
    WHERE NOT is_filled AND pct IS NOT NULL
      AND rate_date >= (SELECT MAX(rate_date) FROM daily_rates) - 60
    GROUP BY currency
)
SELECT RANK() OVER (ORDER BY volatility_pct DESC) AS volatility_rank, stats.*
FROM stats
ORDER BY volatility_rank;

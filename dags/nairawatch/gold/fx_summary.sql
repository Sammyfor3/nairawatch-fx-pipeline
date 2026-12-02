-- GOLD: rebuild today's summary (one row per currency) from the cleaned Silver table.
-- Idempotent: keyed by (as_of_date, currency) so a re-run overwrites instead of duplicating.
-- :as_of is bound by SQLAlchemy.
WITH bounds AS (
    SELECT CAST(:as_of AS DATE) AS as_of, CAST(:as_of AS DATE) - 60 AS window_start
),
series AS (
    SELECT d.currency, d.rate_date, d.ngn_per_unit AS rate, d.is_filled,
           AVG(d.ngn_per_unit) OVER w7 AS ma_7d,
           COUNT(*)            OVER w7 AS days_in_ma,
           100.0 * (d.ngn_per_unit / LAG(d.ngn_per_unit) OVER w - 1) AS pct_change
    FROM daily_rates d
    CROSS JOIN bounds b
    WHERE d.rate_date BETWEEN b.window_start AND b.as_of
    WINDOW w  AS (PARTITION BY d.currency ORDER BY d.rate_date),
           w7 AS (PARTITION BY d.currency ORDER BY d.rate_date
                  ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
),
latest AS (
    SELECT DISTINCT ON (currency) currency, rate AS latest_rate, ma_7d, days_in_ma
    FROM series ORDER BY currency, rate_date DESC
),
lows AS (   -- real observations only: never recommend a day because of a filled value
    SELECT DISTINCT ON (currency) currency, rate AS min_rate, rate_date AS min_rate_date
    FROM series WHERE NOT is_filled ORDER BY currency, rate ASC, rate_date DESC
),
highs AS (
    SELECT DISTINCT ON (currency) currency, rate AS max_rate, rate_date AS max_rate_date
    FROM series WHERE NOT is_filled ORDER BY currency, rate DESC, rate_date DESC
),
stats AS (
    SELECT currency,
           MIN(rate_date) AS period_start, MAX(rate_date) AS period_end, COUNT(*) AS observations,
           STDDEV_SAMP(pct_change) FILTER (WHERE NOT is_filled) AS volatility_pct,
           COUNT(*) FILTER (WHERE NOT is_filled AND ABS(pct_change) > 2) AS days_over_2pct
    FROM series GROUP BY currency
)
INSERT INTO fx_summary (as_of_date, currency, period_start, period_end, observations,
                        latest_rate, ma_7d, latest_vs_ma, pct_vs_ma,
                        min_rate, min_rate_date, max_rate, max_rate_date,
                        volatility_pct, volatility_rank, days_over_2pct)
SELECT b.as_of, s.currency, s.period_start, s.period_end, s.observations,
       l.latest_rate,
       CASE WHEN l.days_in_ma = 7 THEN ROUND(l.ma_7d, 6) END,
       CASE WHEN l.days_in_ma < 7 THEN NULL
            WHEN l.latest_rate > l.ma_7d THEN 'ABOVE'
            WHEN l.latest_rate < l.ma_7d THEN 'BELOW' ELSE 'AT' END,
       CASE WHEN l.days_in_ma = 7 THEN ROUND(100.0 * (l.latest_rate / l.ma_7d - 1), 4) END,
       lo.min_rate, lo.min_rate_date, hi.max_rate, hi.max_rate_date,
       ROUND(s.volatility_pct, 4),
       RANK() OVER (ORDER BY s.volatility_pct DESC NULLS LAST),
       s.days_over_2pct
FROM stats s
JOIN latest l  ON l.currency  = s.currency
JOIN lows   lo ON lo.currency = s.currency
JOIN highs  hi ON hi.currency = s.currency
CROSS JOIN bounds b
ON CONFLICT (as_of_date, currency) DO UPDATE SET
    period_start = EXCLUDED.period_start, period_end = EXCLUDED.period_end,
    observations = EXCLUDED.observations, latest_rate = EXCLUDED.latest_rate,
    ma_7d = EXCLUDED.ma_7d, latest_vs_ma = EXCLUDED.latest_vs_ma, pct_vs_ma = EXCLUDED.pct_vs_ma,
    min_rate = EXCLUDED.min_rate, min_rate_date = EXCLUDED.min_rate_date,
    max_rate = EXCLUDED.max_rate, max_rate_date = EXCLUDED.max_rate_date,
    volatility_pct = EXCLUDED.volatility_pct, volatility_rank = EXCLUDED.volatility_rank,
    days_over_2pct = EXCLUDED.days_over_2pct, updated_at = now();

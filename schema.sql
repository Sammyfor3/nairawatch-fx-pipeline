-- NairaWatch warehouse schema (medallion layout). Safe to run repeatedly.
--   raw_rates   = BRONZE : API responses exactly as received (JSONB)
--   daily_rates = SILVER : cleaned, one row per date and currency
--   fx_summary  = GOLD   : per-currency analytics refreshed on every run

CREATE TABLE IF NOT EXISTS raw_rates (
    source        TEXT         NOT NULL,                 -- fawazahmed0 | exchangerate-api
    rate_date     DATE         NOT NULL,                 -- the date requested / quoted
    base_currency CHAR(3)      NOT NULL,                 -- USD, GBP, EUR, CNY
    payload       JSONB        NOT NULL,                 -- untouched API response
    bronze_path   TEXT         NOT NULL,                 -- raw file this row mirrors
    fetched_at    TIMESTAMPTZ  NOT NULL,                 -- when the raw file was downloaded
    loaded_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    PRIMARY KEY (source, rate_date, base_currency)       -- re-running cannot duplicate
);

CREATE TABLE IF NOT EXISTS daily_rates (
    rate_date     DATE          NOT NULL,
    currency      CHAR(3)       NOT NULL,
    ngn_per_unit  NUMERIC(18,6) NOT NULL CHECK (ngn_per_unit > 0),  -- NGN per 1 unit
    reported_rate NUMERIC(18,6),                         -- value as the API gave it (audit)
    source        TEXT          NOT NULL,
    is_filled     BOOLEAN       NOT NULL DEFAULT FALSE,  -- TRUE = day was missing/invalid and filled
    fill_method   TEXT,                                  -- 'ffill' when is_filled
    is_flagged    BOOLEAN       NOT NULL DEFAULT FALSE,  -- TRUE = rate looked wrong
    flag_reason   TEXT,                                  -- invalid_rate | spike_replaced | suspect_jump
    loaded_at     TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (rate_date, currency),                   -- the unique key
    CHECK (currency IN ('USD','GBP','EUR','CNY'))
);
CREATE INDEX IF NOT EXISTS idx_daily_rates_currency_date ON daily_rates (currency, rate_date);

CREATE TABLE IF NOT EXISTS fx_summary (
    as_of_date      DATE          NOT NULL,              -- the pipeline run date
    currency        CHAR(3)       NOT NULL,
    period_start    DATE          NOT NULL,
    period_end      DATE          NOT NULL,
    observations    INTEGER       NOT NULL,
    latest_rate     NUMERIC(18,6) NOT NULL,
    ma_7d           NUMERIC(18,6),                       -- 7-day moving average at period_end
    latest_vs_ma    TEXT,                                -- ABOVE | BELOW | AT
    pct_vs_ma       NUMERIC(10,4),
    min_rate        NUMERIC(18,6),                       -- best day to buy (lowest)
    min_rate_date   DATE,
    max_rate        NUMERIC(18,6),                       -- worst day to buy (highest)
    max_rate_date   DATE,
    volatility_pct  NUMERIC(10,4),                       -- std dev of daily percent change
    volatility_rank SMALLINT,                            -- 1 = most volatile
    days_over_2pct  INTEGER,                             -- days with |daily move| > 2 percent
    updated_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),
    PRIMARY KEY (as_of_date, currency)
);

# NairaWatch FX Rate Pipeline

An automated daily pipeline that collects NGN exchange rates (USD, GBP, EUR, CNY), cleans and validates them,
stores them in PostgreSQL and answers purchase-timing questions in SQL.
Built for **NairaWatch Imports** (Lagos) as the 10Alytics Data Engineering final capstone.

**Stack:** Python · Pandas · SQLAlchemy · PostgreSQL 16 · Apache Airflow 2.10 · Docker Compose
**Architecture:** Medallion (Bronze → Silver → Gold)

---

## The business problem

NairaWatch pays suppliers in USD, GBP, EUR and CNY, so every swing in the naira changes what a shipment costs.
Finance used to copy rates by hand into Excel: no history, no consistent source, no trend.
This pipeline produces a trusted, daily-updated rates table and answers five questions:

1. How did each currency move against the naira, week by week, over the last 60 days?
2. Which day was the best (lowest) and worst (highest) day to buy each currency?
3. What is the 7-day moving average per currency, and is today above or below it?
4. Which days had a daily move larger than 2%, and for which currencies?
5. Which currency has been the most volatile?

## Architecture

```mermaid
flowchart LR
    subgraph SRC[Sources]
        A1[fawazahmed0 currency-api<br/>60 days x 4 currencies]
        A2[ExchangeRate-API<br/>today's latest rate]
    end
    subgraph AF[Airflow DAG - daily 06:00 UTC]
        T1[ingest] --> T2[clean] --> T3[load] --> T4[summary]
    end
    subgraph BR[BRONZE - raw]
        B1[(data/bronze/*.json)]
        B2[(raw_rates)]
    end
    subgraph SV[SILVER - clean]
        S1[(data/silver/*.csv)]
        S2[(daily_rates)]
    end
    subgraph GD[GOLD - insights]
        G1[(fx_summary)]
        G2[analysis.sql]
    end
    A1 --> T1
    A2 --> T1
    T1 --> B1
    B1 --> T2 --> S1
    B1 --> T3
    S1 --> T3
    T3 --> B2
    T3 --> S2
    S2 --> T4 --> G1
    S2 --> G2
```

| Layer | Stored as | Purpose |
|-------|-----------|---------|
| Bronze | `data/bronze/` JSON files + table `raw_rates` | Raw API responses, exactly as received |
| Silver | `data/silver/` CSV + table `daily_rates` | Cleaned, one row per date and currency |
| Gold | table `fx_summary` + `analysis.sql` | Business answers |

More detail: [`docs/architecture.md`](docs/architecture.md)

## Project structure

```
nairawatch-fx-pipeline/
├── docker-compose.yml        # one command starts Airflow + both PostgreSQL databases
├── Dockerfile                # Airflow image with our code
├── .env.example              # copy to .env (never commit .env)
├── schema.sql                # CREATE TABLE: raw_rates, daily_rates, fx_summary
├── analysis.sql              # the five business questions
├── dags/
│   ├── nairawatch_fx_dag.py  # the Airflow DAG (thin wiring only)
│   └── nairawatch/           # all pipeline code
│       ├── config.py
│       ├── ingestion/        # BRONZE: API clients, retries, raw file store
│       ├── cleaning/         # SILVER: flatten + rules R1-R8
│       ├── loading/          # DB engine + idempotent UPSERT loaders
│       ├── gold/             # fx_summary.sql + runner
│       ├── stages.py  cli.py  alerts.py
├── tests/                    # pytest suite
├── data/                     # bronze/ and silver/ files (git-ignored)
└── docs/                     # architecture, cleaning rules, screenshots
```

## How to run

**Prerequisites:** Docker Desktop (with Compose v2), ~2 GB free RAM. No local Python or PostgreSQL needed.

```bash
git clone https://github.com/Sammyfor3/nairawatch-fx-pipeline.git
cd nairawatch-fx-pipeline

cp .env.example .env          # Windows PowerShell: copy .env.example .env
# edit .env: set the passwords, AIRFLOW_SECRET_KEY and AIRFLOW_FERNET_KEY (commands are in the file)

docker compose up --build
```

Wait until `airflow-webserver` is healthy (first start takes a few minutes), then:

1. Open **http://localhost:8080** and log in with `AIRFLOW_ADMIN_USER` / `AIRFLOW_ADMIN_PASSWORD` from your `.env`.
2. The DAG **`nairawatch_fx_pipeline`** is already un-paused. Press ▶ **Trigger DAG** (or run
   `docker compose exec airflow-scheduler airflow dags trigger nairawatch_fx_pipeline`).
3. Watch `ingest → clean → load → summary` turn green.
4. Check the tables:

```bash
docker exec -it nairawatch-db psql -U nairawatch -d nairawatch -c "
  SELECT 'raw_rates' AS tbl, COUNT(*) FROM raw_rates
  UNION ALL SELECT 'daily_rates', COUNT(*) FROM daily_rates
  UNION ALL SELECT 'fx_summary',  COUNT(*) FROM fx_summary;"
```

5. Run the analysis (works in any shell):

```bash
docker cp analysis.sql nairawatch-db:/tmp/analysis.sql
docker exec -it nairawatch-db psql -U nairawatch -d nairawatch -f /tmp/analysis.sql
```

> Use the user/database names from your `.env` if you changed them.
> The warehouse is also reachable from your own machine (DBeaver, pgAdmin, psql) on **localhost:5433**.
> Port 5433 is used deliberately so it does not clash with a PostgreSQL already installed on port 5432.

**Run the tests** (inside the container, no setup):

```bash
docker compose exec airflow-scheduler python -m pytest /opt/airflow/tests
```

**Stop / reset:** `docker compose down` (keeps data) · `docker compose down -v` (wipes both databases).

### Screenshots

| Airflow: successful DAG run | Tables with row counts |
|---|---|
| ![Airflow run](docs/screenshots/airflow_dag_success.png) | ![Row counts](docs/screenshots/table_row_counts.png) |

## Data source and credit

- **Rates data from [ExchangeRate-API](https://www.exchangerate-api.com)** (open endpoint
  `https://open.er-api.com/v6/latest/USD`): today's latest rate. Called once per run.
- **[fawazahmed0/currency-api](https://github.com/fawazahmed0/exchange-api)**: 60-day history,
  one file per date and base currency (CDN, with fallback host).

Today's USD/GBP/EUR/CNY → NGN come from one USD-based response, so GBP, EUR and CNY are cross rates:
`NGN per GBP = NGN per USD ÷ GBP per USD`.

## Pipeline design

### The DAG

`ingest >> clean >> load >> summary`, scheduled `0 6 * * *` (06:00 UTC = 07:00 Lagos, after the rate API refreshes),
`retries=3` with exponential back-off, `max_active_runs=1`, optional failure alert webhook.
Airflow's own metadata lives in a **separate** PostgreSQL container from the NairaWatch warehouse.

### Safe re-runs (no duplicates)

| Stage | How |
|---|---|
| ingest | Existing raw files are never re-downloaded or overwritten; the rate-limited API is only called if today's file is missing |
| clean | Pure function of Bronze: same input → identical output |
| load | `INSERT … ON CONFLICT DO UPDATE` on primary keys, in one transaction |
| summary | Keyed by `(as_of_date, currency)` |

### Tables

| Table | Layer | Key | Rows (expected) |
|---|---|---|---|
| `raw_rates` | Bronze | `(source, rate_date, base_currency)` | up to 241 per run window |
| `daily_rates` | Silver | `(rate_date, currency)` | 244 (61 days × 4 currencies) |
| `fx_summary` | Gold | `(as_of_date, currency)` | 4 per run date |

## Cleaning decisions

Every rule is documented in full, with reasoning, in [`docs/cleaning_rules.md`](docs/cleaning_rules.md).
Each run also writes `data/silver/cleaning_report_<date>.json` with how many rows each rule changed.

| Rule | Summary |
|---|---|
| R1 Standardise | Codes → UPPERCASE; dates → date type; rates → numeric; unusable rows dropped and counted |
| R2 Deduplicate | One row per date and currency; history source wins over the live source |
| R3 Invalid rate | Missing, zero or negative → set to null, flag `invalid_rate`, keep original in `reported_rate` |
| R4 Complete calendar | Every day in the window gets a row, so gaps become visible |
| R5 Isolated spike | >10% away from both neighbours that agree with each other → data error, flag `spike_replaced` |
| R6 Fill gaps | Forward-fill gaps of ≤ 5 days; longer gaps are not invented. `is_filled = true` |
| R7 Suspect jump | >10% move that persists is kept (could be a real devaluation), flag `suspect_jump` |
| R8 Finalise | 6-decimal precision, `rate > 0`, fixed column set |

**Why forward-fill:** it uses no future data and invents no trend. Its drawback (filled days show 0% change) is handled
by excluding filled rows from every best-day, >2%-move and volatility calculation.

## Findings

*(See the presentation for the story and charts; run `analysis.sql` for live numbers.)*

| Question | Query |
|---|---|
| Q1 Weekly movement | `analysis.sql` → Q1 |
| Q2 Best / worst day | `analysis.sql` → Q2 |
| Q3 7-day moving average | `analysis.sql` → Q3a, Q3b |
| Q4 Moves > 2% | `analysis.sql` → Q4 |
| Q5 Most volatile | `analysis.sql` → Q5 (also `fx_summary.volatility_rank`) |

## Stretch goals included

- Failure alerts: `on_failure_callback` logs and posts to `ALERT_WEBHOOK_URL` (Slack-compatible) if set.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `port is already allocated` on 5433 or 8080 | Change `NAIRAWATCH_DB_HOST_PORT` in `.env`, or stop what is using the port |
| `airflow-init` exits with an error about the Fernet/secret key | Fill `AIRFLOW_FERNET_KEY` and `AIRFLOW_SECRET_KEY` in `.env` |
| Permission denied on `data/` or `logs/` (Linux) | Set `AIRFLOW_UID` to the output of `id -u` |
| Some dates in `data/bronze/_logs/failed_fetches.jsonl` | Expected: "some days may be missing". They are filled by rule R6 |
| Re-running the DAG for an old date | Backfills skip the live-rate API by design (it only describes today) |

## Author

[@Sammyfor3](https://github.com/Sammyfor3), individual submission.

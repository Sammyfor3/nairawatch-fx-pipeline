# Architecture

```mermaid
flowchart LR
    subgraph SRC[Sources]
        A1[fawazahmed0 currency-api<br/>60 days x 4 currencies]
        A2[ExchangeRate-API<br/>open.er-api.com/v6/latest/USD]
    end
    subgraph AF[Airflow DAG - daily 06:00 UTC]
        T1[ingest] --> T2[clean] --> T3[load] --> T4[summary]
    end
    subgraph BR[BRONZE]
        B1[(data/bronze/*.json<br/>raw, untouched)]
        B2[(raw_rates<br/>JSONB)]
    end
    subgraph SV[SILVER]
        S1[(data/silver/*.csv<br/>+ cleaning report)]
        S2[(daily_rates)]
    end
    subgraph GD[GOLD]
        G1[(fx_summary)]
        G2[analysis.sql<br/>5 business questions]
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

## Medallion layers

| Layer | Where | Content | Rule |
|-------|-------|---------|------|
| **Bronze** | `data/bronze/` files and table `raw_rates` | API responses exactly as received | Append-only. Never edited. |
| **Silver** | `data/silver/` CSV and table `daily_rates` | Flattened, validated, gap-filled; one row per date and currency | Every change is flagged and auditable |
| **Gold** | table `fx_summary` and `analysis.sql` | Business-ready metrics per currency | Built only from Silver |

## Module map (`dags/nairawatch/`)

| Module | Responsibility | Touches DB? |
|--------|----------------|-------------|
| `config.py` | Constants and env-driven settings | no |
| `ingestion/` | HTTP session with retries, two API clients, raw file store, ingest orchestration | no |
| `cleaning/` | `flatten.py` (JSON to rows), `rules.py` (R1 to R8), `silver.py` (orchestration and report) | no |
| `loading/` | `db.py` (engine from `.env`), `loaders.py` (UPSERTs) | yes |
| `gold/` | `fx_summary.sql` and its runner | yes |
| `stages.py` | The 4 stages as plain functions | via loading/gold |
| `alerts.py` | Failure notification (stretch goal) | no |
| `../nairawatch_fx_dag.py` | Thin Airflow DAG wiring the stages | no |

Only `loading/` and `gold/` know PostgreSQL exists, so ingestion and cleaning are testable with no database.

## Why re-runs are safe (idempotency)

| Stage | Mechanism |
|-------|-----------|
| ingest | Existing raw files are never re-downloaded or overwritten. The latest-rate API is called only if today's file is missing, so the rate limit is respected. |
| clean | Pure function of Bronze; same input produces byte-identical CSV. |
| load | `INSERT ... ON CONFLICT DO UPDATE` on the primary key, inside one transaction. |
| summary | Keyed by `(as_of_date, currency)`; a re-run overwrites. |

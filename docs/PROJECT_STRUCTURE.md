# NairaWatch: Project Structure

```
nairawatch-fx-pipeline/
│
├── docker-compose.yml            # ONE command starts everything: docker compose up --build
├── Dockerfile                    # Airflow image + our code
├── .env.example                  # template for secrets (real .env is git-ignored)
├── requirements.txt              # extras installed in the image
├── requirements-local.txt        # only for running outside Docker
├── pytest.ini
├── schema.sql                    # CREATE TABLE raw_rates, daily_rates, fx_summary
├── analysis.sql                  # the 5 business questions (window functions)
├── README.md                     # architecture diagram, run steps, cleaning decisions, API credit
│
├── dags/                         # Airflow's code folder
│   ├── nairawatch_fx_dag.py      #   the DAG: ingest >> clean >> load >> summary (thin wiring only)
│   └── nairawatch/               #   all pipeline logic, split by medallion layer
│       ├── config.py             #     constants + environment settings
│       ├── stages.py             #     the 4 stages as plain functions (DAG and CLI both call these)
│       ├── cli.py                #     run without Airflow: python -m nairawatch.cli all
│       ├── alerts.py             #     failure alert (stretch goal)
│       │
│       ├── ingestion/            #   BRONZE
│       │   ├── http.py           #     session with retries + timeout
│       │   ├── fawazahmed0.py    #     60-day history client (CDN + fallback hosts)
│       │   ├── exchangerate_api.py  #  today's rate client
│       │   ├── bronze_store.py   #     raw file store + failure log
│       │   └── pipeline.py       #     orchestrates the downloads
│       │
│       ├── cleaning/             #   SILVER
│       │   ├── flatten.py        #     raw JSON -> one row per date and currency
│       │   ├── rules.py          #     cleaning rules R1-R8 (documented in code)
│       │   └── silver.py         #     runs the rules, writes CSV + cleaning report
│       │
│       ├── loading/              #   PostgreSQL
│       │   ├── db.py             #     engine built from .env
│       │   └── loaders.py        #     idempotent UPSERTs
│       │
│       └── gold/                 #   GOLD
│           ├── fx_summary.sql    #     per-currency metrics
│           └── summary.py        #     runs the SQL
│
├── tests/                        # pytest: cleaning rules, ingestion, retries, re-runs
│   ├── conftest.py
│   ├── test_cleaning.py
│   └── test_ingestion.py
│
├── data/                         # created by the pipeline (git-ignored)
│   ├── bronze/                   #   raw JSON exactly as received  (fawazahmed0/, exchangerate-api/, _logs/)
│   └── silver/                   #   cleaned CSV + cleaning_report_<date>.json
│
├── logs/                         # Airflow logs (git-ignored)
└── docs/
    ├── architecture.md
    ├── cleaning_rules.md         # "Document every rule"
    ├── GIT_WORKFLOW.md
    ├── PROJECT_STRUCTURE.md
    └── screenshots/              # Airflow success + table row counts
```

## Why this structure

| Decision | Reason |
|---|---|
| Code mirrors the medallion layers (`ingestion/` → `cleaning/` → `loading/` + `gold/`) | A reader can find any step in seconds, and each layer is replaceable on its own |
| The DAG file only wires tasks; logic lives in `stages.py` | The same code runs from Airflow, the CLI and the tests |
| Only `loading/` and `gold/` import database code | Ingestion and cleaning are testable with no database running |
| Everything inside `dags/` | The brief requires ingestion, cleaning and loading code in `dags/`; Airflow also puts `dags/` on its Python path, so `from nairawatch import ...` just works |
| `schema.sql` and `analysis.sql` at the root | Required deliverables, easy for a marker to find |
| Two PostgreSQL containers | Airflow's metadata is kept apart from the NairaWatch warehouse, as the brief requires |
| `.env` ignored, `.env.example` committed | No secrets in Git, anyone can start the project |

## Differences from the usual layout

The one deliberate trade-off: the brief says ingestion/cleaning/loading code must be in `dags/`, so the Python
package sits inside `dags/nairawatch/` instead of a top-level `src/`.

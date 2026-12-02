# Git workflow (individual submission)

The brief asks for conventional commits and feature branches. It also says both partners must appear in the
commit history; since this is now an individual submission, confirm with your instructor that a single author is fine.

## One-time setup

```bash
git config --global user.name  "Sammyfor3"
git config --global user.email "Sammyonyia042@gmail.com"

# 1. On github.com create an EMPTY public repo named: nairawatch-fx-pipeline
#    (no README, no .gitignore, no licence: we already have them)
cd nairawatch-fx-pipeline
git init -b main
git remote add origin https://github.com/Sammyfor3/nairawatch-fx-pipeline.git
```

## Branch and commit plan

Make each branch, commit its files, push, open a Pull Request on GitHub, merge, then continue.
Commit as you go, so the history shows your real timeline.

| # | Branch | Files | Commit message |
|---|--------|-------|----------------|
| 0 | `main` | `README.md` (stub), `.gitignore`, `.env.example` | `chore: initialise repository` |
| 1 | `feature/ingestion-bronze` | `dags/nairawatch/config.py`, `dags/nairawatch/ingestion/`, `tests/conftest.py`, `tests/test_ingestion.py`, `pytest.ini` | `feat(ingestion): fetch 60-day history with retries and fallback host` |
| 2 | `feature/cleaning-silver` | `dags/nairawatch/cleaning/`, `tests/test_cleaning.py`, `docs/cleaning_rules.md` | `feat(cleaning): add rules R1-R8 with validation report` |
| 3 | `feature/postgres-schema` | `schema.sql`, `dags/nairawatch/loading/` | `feat(db): add schema and idempotent upsert loaders` |
| 4 | `feature/gold-summary` | `dags/nairawatch/gold/`, `analysis.sql` | `feat(gold): add fx_summary and the five analysis queries` |
| 5 | `feature/airflow-dag` | `dags/nairawatch_fx_dag.py`, `dags/nairawatch/stages.py`, `cli.py`, `alerts.py` | `feat(dag): daily DAG ingest>clean>load>summary with retries` |
| 6 | `feature/docker-stack` | `Dockerfile`, `docker-compose.yml`, `requirements*.txt` | `feat(docker): one-command stack with separate airflow metadata db` |
| 7 | `docs/readme-and-screenshots` | `README.md`, `docs/architecture.md`, `docs/screenshots/*.png`, slides | `docs: add architecture, run steps and screenshots` |

Example for one branch:

```bash
git checkout -b feature/ingestion-bronze
git add dags/nairawatch/config.py dags/nairawatch/ingestion tests/conftest.py tests/test_ingestion.py pytest.ini
git commit -m "feat(ingestion): fetch 60-day history with retries and fallback host"
git push -u origin feature/ingestion-bronze
# open a Pull Request on GitHub -> Merge -> then:
git checkout main && git pull
```

First push of `main`: `git add README.md .gitignore .env.example && git commit -m "chore: initialise repository" && git push -u origin main`

## Conventional commit prefixes

`feat:` new capability · `fix:` bug fix · `docs:` documentation · `test:` tests · `chore:` housekeeping · `refactor:` restructure with no behaviour change

## Before you submit

- [ ] `.env` is **not** in the repo (`git ls-files | grep "^.env$"` prints nothing)
- [ ] Two screenshots saved to `docs/screenshots/` (`airflow_dag_success.png`, `table_row_counts.png`)
- [ ] Slides file added to the repo (or linked)
- [ ] `docker compose down -v && docker compose up --build` works from a fresh clone

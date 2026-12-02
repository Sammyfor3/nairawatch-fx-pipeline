"""NairaWatch daily FX pipeline.

    ingest (Bronze) -> clean (Silver) -> load (PostgreSQL) -> summary (Gold)

* Scheduled daily at 06:00 UTC (07:00 Lagos), after the rates API refreshes at ~00:00 UTC.
* Every task retries 3 times with exponential back-off.
* Every task is idempotent: files are never re-downloaded, loads are UPSERTs keyed on the
  table primary key, and the summary is keyed on (as_of_date, currency).
  Running the same day twice therefore never creates duplicate rows.
* `as_of` is the run's data_interval_end date (= the actual run day for scheduled runs).
"""
from __future__ import annotations

from datetime import datetime, timedelta

from airflow import DAG
from airflow.operators.python import PythonOperator

from nairawatch import stages
from nairawatch.alerts import notify_failure

AS_OF = "{{ data_interval_end | ds }}"

default_args = {
    "owner": "nairawatch",
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "max_retry_delay": timedelta(minutes=15),
    "execution_timeout": timedelta(minutes=20),
    "on_failure_callback": notify_failure,
}

with DAG(
    dag_id="nairawatch_fx_pipeline",
    description="Daily NGN exchange-rate pipeline: Bronze -> Silver -> PostgreSQL -> Gold",
    start_date=datetime(2026, 11, 1),
    schedule="0 6 * * *",
    catchup=False,
    max_active_runs=1,
    default_args=default_args,
    tags=["nairawatch", "fx", "medallion"],
) as dag:

    ingest = PythonOperator(task_id="ingest", python_callable=stages.ingest, op_kwargs={"as_of": AS_OF})
    clean = PythonOperator(task_id="clean", python_callable=stages.clean, op_kwargs={"as_of": AS_OF})
    load = PythonOperator(task_id="load", python_callable=stages.load, op_kwargs={"as_of": AS_OF})
    summary = PythonOperator(task_id="summary", python_callable=stages.summary, op_kwargs={"as_of": AS_OF})

    ingest >> clean >> load >> summary

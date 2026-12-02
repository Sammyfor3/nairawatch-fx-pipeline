# NairaWatch Airflow image: official Airflow + our code baked in.
# (docker-compose mounts ./dags and ./data over these paths for live editing.)
FROM apache/airflow:2.10.5-python3.11

USER airflow
COPY --chown=airflow:root requirements.txt /tmp/requirements.txt
# Airflow already ships pandas, SQLAlchemy, psycopg2 and requests; we only add extras.
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY --chown=airflow:root dags/       /opt/airflow/dags/
COPY --chown=airflow:root schema.sql  /opt/airflow/sql/schema.sql
COPY --chown=airflow:root tests/      /opt/airflow/tests/
COPY --chown=airflow:root pytest.ini  /opt/airflow/pytest.ini

ENV PYTHONPATH=/opt/airflow/dags \
    DATA_DIR=/opt/airflow/data \
    SCHEMA_PATH=/opt/airflow/sql/schema.sql

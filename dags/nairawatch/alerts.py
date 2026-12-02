"""Stretch goal: failure alerts. Logs always; also posts to a Slack-compatible webhook
when ALERT_WEBHOOK_URL is set in .env."""
from __future__ import annotations

import logging
import os

import requests

log = logging.getLogger(__name__)


def notify_failure(context: dict) -> None:
    ti = context.get("task_instance")
    message = (f":rotating_light: NairaWatch task failed - dag={context.get('dag').dag_id} "
               f"task={ti.task_id} run={context.get('run_id')} try={ti.try_number} "
               f"error={context.get('exception')}")
    log.error(message)
    url = os.getenv("ALERT_WEBHOOK_URL")
    if url:
        try:
            requests.post(url, json={"text": message}, timeout=10)
        except requests.RequestException as exc:  # an alert must never crash the callback
            log.error("Could not send alert: %r", exc)

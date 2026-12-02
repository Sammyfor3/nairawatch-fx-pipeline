"""Client for open.er-api.com (today's latest rates, USD base, updates once a day).

Rates data from ExchangeRate-API, https://www.exchangerate-api.com
"""
from __future__ import annotations

import json

import requests

from .http import timeout

URL = "https://open.er-api.com/v6/latest/USD"


def fetch_latest(session: requests.Session) -> bytes:
    """Return the raw response bytes. Raises on any failure so the Airflow task
    retries; the endpoint is rate-limited, so the pipeline calls it once per run."""
    resp = session.get(URL, timeout=timeout())
    resp.raise_for_status()
    payload = json.loads(resp.content)
    if payload.get("result") != "success" or "rates" not in payload:
        raise ValueError(f"ExchangeRate-API returned an unexpected body: {str(payload)[:200]}")
    return resp.content

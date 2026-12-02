"""HTTP session with automatic retry + exponential backoff."""
from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .. import config


def build_session() -> requests.Session:
    """Session that retries connection errors and 429/5xx responses.
    404 is NOT retried: it means 'this date does not exist' (a missing day)."""
    retry = Retry(
        total=config.HTTP_RETRIES,
        backoff_factor=config.HTTP_BACKOFF,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=retry)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "nairawatch-fx-pipeline/1.0"})
    return session


def timeout() -> tuple[float, float]:
    return (config.HTTP_CONNECT_TIMEOUT, config.HTTP_READ_TIMEOUT)

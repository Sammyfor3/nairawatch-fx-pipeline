"""Client for the fawazahmed0 currency-api (60-day history, one file per date+base).

Response shape: {"date": "2026-11-20", "usd": {"ngn": 1450.12, "gbp": 0.79, ...}}
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date

import requests

from .http import timeout

log = logging.getLogger(__name__)

PRIMARY_URL = "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{date}/v1/currencies/{base}.json"
# The assignment PDF and the onboarding slide spell the fallback host differently
# (currencyapi vs currency-api), so we try both, in order.
FALLBACK_URLS = (
    "https://{date}.currency-api.pages.dev/v1/currencies/{base}.json",
    "https://{date}.currencyapi.pages.dev/v1/currencies/{base}.json",
)


@dataclass(frozen=True)
class FetchResult:
    rate_date: date
    base: str
    content: bytes | None   # exact bytes received, untouched (Bronze)
    url: str | None
    error: str | None

    @property
    def ok(self) -> bool:
        return self.content is not None


def candidate_urls(rate_date: date, base: str) -> list[str]:
    d = rate_date.isoformat()
    return [u.format(date=d, base=base) for u in (PRIMARY_URL, *FALLBACK_URLS)]


def fetch_rate_file(session: requests.Session, rate_date: date, base: str) -> FetchResult:
    """Try the CDN, then each fallback host. Never raises: failures are returned
    so the caller can log the date and carry on."""
    errors: list[str] = []
    for url in candidate_urls(rate_date, base):
        try:
            resp = session.get(url, timeout=timeout())
            if resp.status_code != 200:
                errors.append(f"{url} -> HTTP {resp.status_code}")
                continue
            payload = json.loads(resp.content)  # must be valid JSON
            if not isinstance(payload.get(base), dict):
                errors.append(f"{url} -> unexpected structure (no '{base}' object)")
                continue
            return FetchResult(rate_date, base, resp.content, url, None)
        except (requests.RequestException, ValueError, AttributeError) as exc:
            errors.append(f"{url} -> {exc!r}")
    return FetchResult(rate_date, base, None, None, " | ".join(errors))

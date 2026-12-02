import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dags"))

from nairawatch import config  # noqa: E402

AS_OF = date(2026, 11, 29)


def fawaz_payload(d: date, base: str, ngn):
    return json.dumps({"date": d.isoformat(), base: {"ngn": ngn, "eur": 0.9}})


@pytest.fixture
def as_of():
    return AS_OF


@pytest.fixture
def bronze(tmp_path):
    """A Bronze folder with a clean, gently rising series plus planted problems."""
    from nairawatch.ingestion.bronze_store import raw_path, write_raw
    base_rate = {"usd": 1450.0, "gbp": 1850.0, "eur": 1600.0, "cny": 200.0}
    for i, d in enumerate(config.history_dates(AS_OF)):
        for b in config.CURRENCIES:
            rate = base_rate[b] * (1 + 0.001 * i)
            if b == "usd" and d == AS_OF - timedelta(days=30):
                continue                      # 1 missing day
            if b == "gbp" and AS_OF - timedelta(days=20) <= d <= AS_OF - timedelta(days=18):
                continue                      # 3-day gap
            if b == "eur" and d == AS_OF - timedelta(days=10):
                rate = 0                      # zero rate
            if b == "eur" and d == AS_OF - timedelta(days=11):
                rate = -5                     # negative rate
            if b == "cny" and d == AS_OF - timedelta(days=15):
                rate = rate * 3               # isolated spike
            if b == "usd" and d == AS_OF - timedelta(days=5):
                rate = None                   # ngn missing in payload
            write_raw(raw_path(tmp_path, config.SOURCE_FAWAZ, d, b), fawaz_payload(d, b, rate).encode())
    today = {"result": "success", "base_code": "USD",
             "rates": {"USD": 1, "NGN": 1500.0, "GBP": 0.8, "EUR": 0.92, "CNY": 7.2}}
    write_raw(raw_path(tmp_path, config.SOURCE_ERAPI, AS_OF, "usd"), json.dumps(today).encode())
    return tmp_path

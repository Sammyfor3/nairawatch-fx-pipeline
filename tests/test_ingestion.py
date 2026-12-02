import json
from datetime import timedelta

import pytest

from nairawatch import config
from nairawatch.ingestion import fawazahmed0
from nairawatch.ingestion.pipeline import run_ingest


class FakeResp:
    def __init__(self, status=200, body=b""):
        self.status_code, self.content = status, body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Serves fawazahmed0 URLs; can make chosen dates fail on the CDN or everywhere."""
    def __init__(self, today, cdn_down_dates=(), missing_dates=(), er_ok=True):
        self.calls, self.today = [], today
        self.cdn_down, self.missing, self.er_ok = set(cdn_down_dates), set(missing_dates), er_ok

    def get(self, url, timeout=None):
        self.calls.append(url)
        if "open.er-api.com" in url:
            if not self.er_ok:
                return FakeResp(500)
            return FakeResp(200, json.dumps({"result": "success", "rates": {"NGN": 1500, "GBP": .8}}).encode())
        base = url.rsplit("/", 1)[1].split(".")[0]
        date_s = [p for p in url.replace("@", "/").replace("//", "/").replace(".currency", "/").split("/")
                  if p[:2] == "20" and len(p) >= 10][0][:10]
        if date_s in self.missing:
            return FakeResp(404)
        if date_s in self.cdn_down and "jsdelivr" in url:
            return FakeResp(503)
        return FakeResp(200, json.dumps({"date": date_s, base: {"ngn": 1450.0}}).encode())


def test_candidate_urls_cover_primary_and_both_fallbacks(as_of):
    urls = fawazahmed0.candidate_urls(as_of, "usd")
    assert urls[0].startswith("https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@2026-11-29/")
    assert any("2026-11-29.currency-api.pages.dev" in u for u in urls)
    assert any("2026-11-29.currencyapi.pages.dev" in u for u in urls)


def test_ingest_downloads_everything_and_keeps_raw_bytes(tmp_path, as_of, monkeypatch):
    monkeypatch.setattr("nairawatch.ingestion.pipeline.datetime", _FrozenNow(as_of))
    s = FakeSession(as_of)
    out = run_ingest(as_of, tmp_path, s)
    assert out["downloaded"] == 240 and out["failed"] == 0 and out["today"] == "downloaded"
    f = tmp_path / "fawazahmed0" / (as_of - timedelta(days=1)).isoformat() / "usd.json"
    assert json.loads(f.read_bytes())["usd"]["ngn"] == 1450.0
    assert (tmp_path / "exchangerate-api" / as_of.isoformat() / "usd.json").exists()


def test_rerun_makes_no_new_requests_and_no_duplicates(tmp_path, as_of, monkeypatch):
    monkeypatch.setattr("nairawatch.ingestion.pipeline.datetime", _FrozenNow(as_of))
    run_ingest(as_of, tmp_path, FakeSession(as_of))
    s2 = FakeSession(as_of)
    out = run_ingest(as_of, tmp_path, s2)
    assert out["already_present"] == 240 and out["downloaded"] == 0
    assert s2.calls == []                       # also: latest-rate API NOT called twice
    assert len(list(tmp_path.glob("fawazahmed0/*/*.json"))) == 240


def test_fallback_host_used_when_cdn_fails(tmp_path, as_of, monkeypatch):
    monkeypatch.setattr("nairawatch.ingestion.pipeline.datetime", _FrozenNow(as_of))
    bad = (as_of - timedelta(days=3)).isoformat()
    s = FakeSession(as_of, cdn_down_dates=[bad])
    out = run_ingest(as_of, tmp_path, s)
    assert out["failed"] == 0
    assert any(bad in u and "pages.dev" in u for u in s.calls)


def test_missing_day_is_logged_not_fatal(tmp_path, as_of, monkeypatch):
    monkeypatch.setattr("nairawatch.ingestion.pipeline.datetime", _FrozenNow(as_of))
    miss = (as_of - timedelta(days=7)).isoformat()
    out = run_ingest(as_of, tmp_path, FakeSession(as_of, missing_dates=[miss]))
    assert out["failed"] == 4 and out["downloaded"] == 236
    lines = (tmp_path / "_logs" / "failed_fetches.jsonl").read_text().splitlines()
    assert len(lines) == 4 and miss in lines[0]


def test_latest_api_failure_fails_the_task(tmp_path, as_of, monkeypatch):
    monkeypatch.setattr("nairawatch.ingestion.pipeline.datetime", _FrozenNow(as_of))
    with pytest.raises(RuntimeError):
        run_ingest(as_of, tmp_path, FakeSession(as_of, er_ok=False))


def test_backfill_skips_latest_api(tmp_path, as_of):
    out = run_ingest(as_of - timedelta(days=30), tmp_path, FakeSession(as_of))
    assert out["today"] == "skipped_backfill"


class _FrozenNow:
    """Stand-in for the `datetime` class inside pipeline.py so 'today' == as_of."""
    def __init__(self, d): self._d = d
    def now(self, tz=None):
        from datetime import datetime as real
        return real(self._d.year, self._d.month, self._d.day, 6, 0, tzinfo=tz)

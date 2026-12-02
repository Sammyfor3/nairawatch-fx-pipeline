"""Gold: refresh fx_summary for the run date using the SQL file next to this module."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from sqlalchemy import text

SQL_FILE = Path(__file__).with_name("fx_summary.sql")


def build_fx_summary(engine, as_of: date) -> int:
    with engine.begin() as conn:
        conn.execute(text(SQL_FILE.read_text(encoding="utf-8")), {"as_of": as_of})
        return conn.execute(text("SELECT COUNT(*) FROM fx_summary WHERE as_of_date = :d"),
                            {"d": as_of}).scalar_one()

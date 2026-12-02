"""Run stages without Airflow (debugging / demos):

    cd dags && python -m nairawatch.cli all --as-of 2026-11-29
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import date

from .stages import STAGES


def main() -> None:
    p = argparse.ArgumentParser(description="NairaWatch FX pipeline")
    p.add_argument("stage", choices=[*STAGES, "all"])
    p.add_argument("--as-of", default=date.today().isoformat(), help="run date, YYYY-MM-DD")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for name in (STAGES if args.stage == "all" else [args.stage]):
        print(name, json.dumps(STAGES[name](args.as_of), default=str))


if __name__ == "__main__":
    main()

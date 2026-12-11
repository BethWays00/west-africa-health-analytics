"""Regenerate the coverage table from the fixed SQL, without importing matplotlib.

The full analysis pipeline pulls in matplotlib for the figures. That is fine on a
normal machine but unnecessary when only a table needs refreshing, so this small
entry point exists for exactly that case.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src import config  # noqa: E402


def main() -> int:
    sql = (config.PROJECT_ROOT / "sql" / "04_coverage.sql").read_text(encoding="utf-8")
    with sqlite3.connect(config.DB_PATH) as conn:
        coverage = pd.read_sql_query(sql, conn)

    out = config.REPORT_DIR / "tables" / "coverage.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    coverage.to_csv(out, index=False)

    print(coverage[["indicator_code", "observations", "pct_of_possible"]]
          .to_string(index=False))
    print()
    print(f"max pct_of_possible: {coverage['pct_of_possible'].max()}")
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

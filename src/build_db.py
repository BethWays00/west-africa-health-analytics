"""Turn the raw downloads in data/raw into a small, auditable SQLite database.

Design choices, and why:

* Raw JSON is never edited. Parsing happens here so the source can be re-read.
* Rows with a null value are dropped but counted, so missingness is visible
  rather than invisible.
* Out-of-range values are flagged, not deleted. A percentage above 100 is
  usually a units problem in the source and is worth a human look.
* Every observation carries its source and fetch timestamp, so any number on
  the dashboard can be traced back to a specific download.

    python -m src.build_db
"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter

from src import config


def load_raw(indicator_code: str) -> dict:
    """Read one saved raw download."""
    for slug in ("worldbank", "who"):
        path = config.RAW_DIR / f"{slug}_{indicator_code}.json"
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    raise FileNotFoundError(
        f"no raw file for {indicator_code}; run `python -m src.fetch` first"
    )


def parse_world_bank(record: dict) -> tuple[list[dict], list[dict]]:
    """Extract tidy rows and data-quality notes from a World Bank payload."""
    rows: list[dict] = []
    issues: list[dict] = []
    payload = record["payload"]
    body = payload[1] if len(payload) > 1 else []

    known = set(config.COUNTRY_CODES)
    skipped_unknown = 0
    skipped_null = 0
    skipped_year = 0

    for item in body or []:
        code = item.get("countryiso3code") or item.get("country", {}).get("id")
        if code not in known:
            skipped_unknown += 1
            continue
        value = item.get("value")
        if value is None:
            skipped_null += 1
            continue
        try:
            year = int(item["date"])
        except (KeyError, TypeError, ValueError):
            skipped_year += 1
            continue
        if not config.START_YEAR <= year <= config.END_YEAR:
            skipped_year += 1
            continue
        rows.append(
            {
                "country_code": code,
                "indicator_code": record["indicator"],
                "year": year,
                "value": float(value),
                "source": record["source"],
                "fetched_at": record["fetched_at"],
            }
        )

    if skipped_null:
        issues.append(
            {
                "country_code": None,
                "indicator_code": record["indicator"],
                "issue": "null_values_dropped",
                "detail": f"{skipped_null} country-years reported no value",
            }
        )
    if skipped_unknown or skipped_year:
        issues.append(
            {
                "country_code": None,
                "indicator_code": record["indicator"],
                "issue": "rows_excluded",
                "detail": (
                    f"{skipped_unknown} rows for countries outside the study, "
                    f"{skipped_year} rows with a missing or out-of-window year"
                ),
            }
        )
    return rows, issues


def parse_who(record: dict) -> tuple[list[dict], list[dict]]:
    """Extract tidy rows and data-quality notes from a WHO GHO payload."""
    rows: list[dict] = []
    issues: list[dict] = []

    known = set(config.COUNTRY_CODES)
    skipped_null = 0
    skipped_year = 0

    for item in record["payload"].get("value", []):
        code = item.get("SpatialDim")
        if code not in known:
            continue
        if item.get("Dim1") not in (None, config.WHO_SEX_FILTER):
            continue
        value = item.get("NumericValue")
        if value is None:
            skipped_null += 1
            continue
        year = item.get("TimeDim")
        if not isinstance(year, int):
            skipped_year += 1
            continue
        if not config.START_YEAR <= year <= config.END_YEAR:
            skipped_year += 1
            continue
        rows.append(
            {
                "country_code": code,
                "indicator_code": record["indicator"],
                "year": year,
                "value": float(value),
                "source": record["source"],
                "fetched_at": record["fetched_at"],
            }
        )

    if skipped_null:
        issues.append(
            {
                "country_code": None,
                "indicator_code": record["indicator"],
                "issue": "null_values_dropped",
                "detail": f"{skipped_null} country-years reported no value",
            }
        )
    if skipped_year:
        issues.append(
            {
                "country_code": None,
                "indicator_code": record["indicator"],
                "issue": "rows_excluded",
                "detail": f"{skipped_year} rows with a missing or out-of-window year",
            }
        )
    return rows, issues


def deduplicate(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Collapse duplicate country-indicator-year rows, keeping the last seen."""
    seen: dict[tuple[str, str, int], dict] = {}
    duplicates: Counter[tuple[str, str]] = Counter()

    for row in rows:
        key = (row["country_code"], row["indicator_code"], row["year"])
        if key in seen:
            duplicates[(row["country_code"], row["indicator_code"])] += 1
        seen[key] = row

    issues = [
        {
            "country_code": country,
            "indicator_code": indicator,
            "issue": "duplicate_rows_collapsed",
            "detail": f"{count} duplicate year rows, last value kept",
        }
        for (country, indicator), count in duplicates.items()
    ]
    return list(seen.values()), issues


def plausibility_issues(rows: list[dict]) -> list[dict]:
    """Flag values outside the range each indicator can physically take."""
    issues: list[dict] = []
    percent_codes = {
        ind.code for ind in config.ALL_INDICATORS if "%" in ind.unit
    }
    for row in rows:
        code, value = row["indicator_code"], row["value"]
        if value < 0:
            issues.append(
                {
                    "country_code": row["country_code"],
                    "indicator_code": code,
                    "issue": "negative_value",
                    "detail": f"{value} in {row['year']}, which cannot be right",
                }
            )
        elif code in percent_codes and value > 100:
            issues.append(
                {
                    "country_code": row["country_code"],
                    "indicator_code": code,
                    "issue": "percentage_above_100",
                    "detail": f"{value} in {row['year']}, worth checking against source",
                }
            )
    return issues


def coverage_issues(rows: list[dict]) -> list[dict]:
    """Report missing years inside the study window for every country indicator."""
    expected = set(range(config.START_YEAR, config.END_YEAR + 1))
    present: dict[tuple[str, str], set[int]] = {}
    for row in rows:
        present.setdefault((row["country_code"], row["indicator_code"]), set()).add(
            row["year"]
        )

    issues: list[dict] = []
    for (country, indicator), years in sorted(present.items()):
        missing = sorted(expected - years)
        if not missing:
            continue
        severity = "focus" if country == config.FOCUS_COUNTRY else "other"
        issues.append(
            {
                "country_code": country,
                "indicator_code": indicator,
                "issue": f"missing_years_{severity}",
                "detail": (
                    f"{len(missing)} of {len(expected)} years absent "
                    f"(first {missing[0]}, last {missing[-1]})"
                ),
            }
        )
    return issues


def write_database(db_path, country_rows, indicator_rows, observation_rows, issues):
    """Create the schema and load every table in one transaction."""
    if db_path.exists():
        db_path.unlink()

    schema = (config.PROJECT_ROOT / "sql" / "01_schema.sql").read_text(encoding="utf-8")

    with sqlite3.connect(db_path) as conn:
        conn.executescript(schema)
        conn.executemany(
            "INSERT INTO countries VALUES (?, ?, ?, ?)",
            [
                (c.code, c.name, c.role, c.region)
                for c in config.COUNTRIES
            ],
        )
        conn.executemany(
            "INSERT INTO indicators VALUES (?, ?, ?, ?, ?, ?)",
            [
                (i.code, i.name, i.unit, i.source, i.better, i.note)
                for i in config.ALL_INDICATORS
            ],
        )
        conn.executemany(
            "INSERT INTO observations VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    r["country_code"],
                    r["indicator_code"],
                    r["year"],
                    r["value"],
                    r["source"],
                    r["fetched_at"],
                )
                for r in observation_rows
            ],
        )
        conn.executemany(
            "INSERT INTO data_quality (country_code, indicator_code, issue, detail) "
            "VALUES (?, ?, ?, ?)",
            [
                (i["country_code"], i["indicator_code"], i["issue"], i["detail"])
                for i in issues
            ],
        )
        conn.commit()


def main() -> int:
    config.ensure_dirs()
    all_rows: list[dict] = []
    all_issues: list[dict] = []

    for indicator in config.WORLD_BANK_INDICATORS:
        record = load_raw(indicator.code)
        rows, issues = parse_world_bank(record)
        all_rows.extend(rows)
        all_issues.extend(issues)
        print(f"{indicator.code:18} {len(rows):5} rows")

    for indicator in config.WHO_INDICATORS:
        record = load_raw(indicator.code)
        rows, issues = parse_who(record)
        all_rows.extend(rows)
        all_issues.extend(issues)
        print(f"{indicator.code:18} {len(rows):5} rows")

    all_rows, dup_issues = deduplicate(all_rows)
    all_issues.extend(dup_issues)
    all_issues.extend(plausibility_issues(all_rows))
    all_issues.extend(coverage_issues(all_rows))

    write_database(
        config.DB_PATH,
        [c.code for c in config.COUNTRIES],
        [i.code for i in config.ALL_INDICATORS],
        all_rows,
        all_issues,
    )

    print()
    print(f"database: {config.DB_PATH}")
    print(f"observations: {len(all_rows)}")
    print(f"data-quality notes: {len(all_issues)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Tests for the parts of the pipeline that could silently produce wrong numbers.

Run with:  python -m pytest -q
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src import analysis, build_db, config  # noqa: E402


def world_bank_record(rows: list[dict]) -> dict:
    """A minimal World Bank payload shaped like the real API response."""
    return {
        "source": "World Bank",
        "indicator": "SH.DYN.MORT",
        "url": "test",
        "fetched_at": "2026-01-01T00:00:00+00:00",
        "payload": [
            {"page": 1, "pages": 1, "total": len(rows)},
            rows,
        ],
    }


def who_record(rows: list[dict]) -> dict:
    """A minimal WHO payload shaped like the real API response."""
    return {
        "source": "WHO GHO",
        "indicator": "NCDMORT3070",
        "url": "test",
        "fetched_at": "2026-01-01T00:00:00+00:00",
        "payload": {"value": rows},
    }


def test_world_bank_null_values_are_dropped_and_counted():
    record = world_bank_record(
        [
            {"countryiso3code": "NGA", "date": "2019", "value": 120.0},
            {"countryiso3code": "NGA", "date": "2020", "value": None},
            {"countryiso3code": "GHA", "date": "2019", "value": 45.0},
        ]
    )
    rows, issues = build_db.parse_world_bank(record)

    assert len(rows) == 2
    assert {row["year"] for row in rows} == {2019}
    assert any(issue["issue"] == "null_values_dropped" for issue in issues)


def test_world_bank_excludes_countries_outside_the_study():
    record = world_bank_record(
        [
            {"countryiso3code": "NGA", "date": "2019", "value": 120.0},
            {"countryiso3code": "FRA", "date": "2019", "value": 5.0},
        ]
    )
    rows, issues = build_db.parse_world_bank(record)

    assert [row["country_code"] for row in rows] == ["NGA"]
    assert any(issue["issue"] == "rows_excluded" for issue in issues)


def test_world_bank_drops_years_outside_the_window():
    record = world_bank_record(
        [
            {"countryiso3code": "NGA", "date": "1998", "value": 200.0},
            {"countryiso3code": "NGA", "date": "2019", "value": 120.0},
        ]
    )
    rows, _ = build_db.parse_world_bank(record)

    assert [row["year"] for row in rows] == [2019]


def test_who_keeps_only_both_sexes_rows():
    record = who_record(
        [
            {"SpatialDim": "NGA", "TimeDim": 2019, "Dim1": "SEX_BTSX",
             "NumericValue": 19.5},
            {"SpatialDim": "NGA", "TimeDim": 2019, "Dim1": "SEX_MLE",
             "NumericValue": 21.0},
            {"SpatialDim": "NGA", "TimeDim": 2019, "Dim1": "SEX_FMLE",
             "NumericValue": 18.0},
        ]
    )
    rows, _ = build_db.parse_who(record)

    assert len(rows) == 1
    assert rows[0]["value"] == pytest.approx(19.5)


def test_duplicate_rows_collapse_to_the_last_seen_value():
    rows = [
        {"country_code": "NGA", "indicator_code": "X", "year": 2019, "value": 1.0},
        {"country_code": "NGA", "indicator_code": "X", "year": 2019, "value": 2.0},
    ]
    deduped, issues = build_db.deduplicate(rows)

    assert len(deduped) == 1
    assert deduped[0]["value"] == pytest.approx(2.0)
    assert issues[0]["issue"] == "duplicate_rows_collapsed"


def test_impossible_values_are_flagged_not_removed():
    rows = [
        {"country_code": "NGA", "indicator_code": "SP.DYN.LE00.IN",
         "year": 2019, "value": -3.0},
        {"country_code": "NGA", "indicator_code": "SH.IMM.IDPT",
         "year": 2019, "value": 140.0},
    ]
    issues = build_db.plausibility_issues(rows)
    flagged = {issue["issue"] for issue in issues}

    assert "negative_value" in flagged
    assert "percentage_above_100" in flagged
    assert len(rows) == 2  # nothing deleted


def test_missing_years_are_reported_for_each_country_indicator():
    rows = [
        {"country_code": "NGA", "indicator_code": "SH.DYN.MORT", "year": year,
         "value": 100.0}
        for year in (2000, 2001, 2002)
    ]
    issues = build_db.coverage_issues(rows)

    window = config.END_YEAR - config.START_YEAR + 1
    expected_missing = window - 3

    assert len(issues) == 1
    assert "missing_years_focus" == issues[0]["issue"]
    assert f"{expected_missing} of {window}" in issues[0]["detail"]


def test_spearman_matches_hand_calculation():
    # Perfectly rank-aligned data must give exactly 1.0, reversed exactly -1.0.
    left = pd.Series([1, 2, 3, 4, 5])
    assert analysis.spearman(left, pd.Series([10, 20, 30, 40, 50])) == pytest.approx(1.0)
    assert analysis.spearman(left, pd.Series([50, 40, 30, 20, 10])) == pytest.approx(-1.0)


def test_format_value_does_not_round_small_rates_away():
    # Physicians per 1,000 can legitimately be below one; it must not read as 0.
    assert analysis.format_value(0.38, "SH.MED.PHYS.ZS") == "0.38"
    assert analysis.format_value(116.8, "SH.DYN.MORT") == "117"
    assert analysis.format_value(19.0, "NCDMORT3070") == "19.0%"
    assert analysis.format_value(66.82, "SH.XPD.CHEX.PC.CD") == "US$66.8"
    assert analysis.format_value(float("nan"), "SH.DYN.MORT") == "not reported"


@pytest.fixture()
def small_database(tmp_path: Path) -> Path:
    """A two-country, three-year database built from the real schema."""
    db_path = tmp_path / "test.db"
    observations = []
    for code, base in (("NGA", 120.0), ("GHA", 50.0)):
        for offset, year in enumerate((2000, 2001, 2002)):
            observations.append(
                {
                    "country_code": code,
                    "indicator_code": "SH.DYN.MORT",
                    "year": year,
                    "value": base - offset,
                    "source": "World Bank",
                    "fetched_at": "2026-01-01T00:00:00+00:00",
                }
            )
    build_db.write_database(
        db_path,
        [c.code for c in config.COUNTRIES],
        [i.code for i in config.ALL_INDICATORS],
        observations,
        [],
    )
    return db_path


def test_saved_sql_queries_run_and_return_the_expected_shape(small_database: Path):
    with sqlite3.connect(small_database) as conn:
        latest = analysis.latest_values(conn)
        change = analysis.change_over_time(conn)
        coverage = analysis.coverage(conn)

    assert len(latest) == 2
    assert set(latest["year"]) == {2002}

    nigeria = change[change["country_code"] == "NGA"].iloc[0]
    assert nigeria["first_year"] == 2000
    assert nigeria["absolute_change"] == pytest.approx(-2.0)

    assert len(coverage) == len(config.ALL_INDICATORS)


def test_rank_is_suppressed_for_indicators_with_no_better_direction():
    # Urban share is neither good nor bad, so a rank would imply a judgement.
    assert analysis._rank_within("SP.URB.TOTL.IN.ZS", pd.DataFrame(), 2023) is None

"""Download every indicator from the World Bank and WHO into data/raw.

Run this once with a network connection. Everything downstream reads the saved
JSON, so the analysis and the dashboard work offline and stay reproducible.

    python -m src.fetch            # download and save
    python -m src.fetch --offline  # reuse what is already on disk
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from src import config

USER_AGENT = "west-africa-health-analytics/1.0 (portfolio project)"
REQUEST_TIMEOUT = 45
RETRIES = 5
POLITE_DELAY = 0.6


class FetchError(RuntimeError):
    """Raised when a download fails after every retry."""


def _get_json(url: str) -> object:
    """Fetch JSON with retries and a clear failure message."""
    last_error: Exception | None = None
    for attempt in range(1, RETRIES + 1):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                return json.loads(response.read().decode("utf-8"))
        except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt < RETRIES:
                time.sleep(POLITE_DELAY * attempt * 2)
    raise FetchError(f"{url} failed after {RETRIES} attempts: {last_error}")


def world_bank_url(indicator_code: str, countries: tuple[str, ...]) -> str:
    """Build the World Bank API URL for one indicator across many countries."""
    joined = ";".join(countries)
    params = urllib.parse.urlencode(
        {
            "format": "json",
            "per_page": 20000,
            "date": f"{config.START_YEAR}:{config.END_YEAR}",
        }
    )
    return (
        f"{config.WORLD_BANK_BASE}/country/{joined}/indicator/"
        f"{indicator_code}?{params}"
    )


def who_url(indicator_code: str, country_code: str) -> str:
    """Build the WHO GHO API URL for one indicator in one country.

    The GHO API rejects very large $top values and long OR filters, so the
    caller walks countries one at a time and merges the rows.
    """
    query = urllib.parse.urlencode(
        {
            "$filter": (
                f"SpatialDim eq '{country_code}' and Dim1 eq '{config.WHO_SEX_FILTER}'"
            ),
        }
    )
    return f"{config.WHO_BASE}/{indicator_code}?{query}"


def fetch_world_bank(indicator_code: str) -> dict:
    """Download one World Bank indicator and return the raw payload plus metadata."""
    url = world_bank_url(indicator_code, config.COUNTRY_CODES)
    payload = _get_json(url)
    if not isinstance(payload, list) or len(payload) < 2:
        raise FetchError(f"unexpected World Bank payload for {indicator_code}")
    return {
        "source": "World Bank",
        "indicator": indicator_code,
        "url": url,
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "payload": payload,
    }


def fetch_who(indicator_code: str) -> dict:
    """Download one WHO GHO indicator for every country, one request each."""
    rows: list[dict] = []
    urls: list[str] = []
    for country_code in config.WHO_COUNTRY_CODES:
        url = who_url(indicator_code, country_code)
        urls.append(url)
        payload = _get_json(url)
        if not isinstance(payload, dict) or "value" not in payload:
            raise FetchError(f"unexpected WHO payload for {indicator_code}")
        rows.extend(payload["value"])
        time.sleep(POLITE_DELAY / 2)

    return {
        "source": "WHO GHO",
        "indicator": indicator_code,
        "url": f"{config.WHO_BASE}/{indicator_code}",
        "request_count": len(urls),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "payload": {"value": rows},
    }


def raw_path(source: str, indicator_code: str):
    """Where the raw JSON for one indicator is kept."""
    slug = "worldbank" if source == "World Bank" else "who"
    return config.RAW_DIR / f"{slug}_{indicator_code}.json"


def save_raw(record: dict) -> None:
    """Write one raw download to disk and update the manifest."""
    path = raw_path(record["source"], record["indicator"])
    path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")

    manifest_path = config.RAW_DIR / "manifest.json"
    manifest = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest[record["indicator"]] = {
        "source": record["source"],
        "url": record["url"],
        "fetched_at": record["fetched_at"],
        "file": path.name,
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Download indicator data.")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="reuse files already in data/raw instead of downloading",
    )
    args = parser.parse_args()

    config.ensure_dirs()

    jobs = [(fetch_world_bank, ind) for ind in config.WORLD_BANK_INDICATORS]
    jobs += [(fetch_who, ind) for ind in config.WHO_INDICATORS]

    failures: list[str] = []
    for fetch, indicator in jobs:
        target = raw_path(indicator.source, indicator.code)
        if args.offline:
            if target.exists():
                print(f"cached  {indicator.code}")
            else:
                print(f"MISSING {indicator.code} (run without --offline)")
                failures.append(indicator.code)
            continue

        try:
            record = fetch(indicator.code)
            save_raw(record)
            print(f"fetched {indicator.code:18} from {record['source']}")
        except FetchError as exc:
            print(f"FAILED  {indicator.code:18} {exc}")
            failures.append(indicator.code)
        time.sleep(POLITE_DELAY)

    print()
    print(f"{len(jobs) - len(failures)}/{len(jobs)} indicators available")
    if failures:
        print("incomplete: " + ", ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

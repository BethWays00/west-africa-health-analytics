# West Africa Health Analytics

By **Elizabeth Ojoye Ayomide**, also known as **Beth**, founder of [Bethways](https://bethways.netlify.app/#bethways).

A reproducible analysis and interactive dashboard on one question:

> **Is Nigeria's health burden shifting faster than its health system and financing
> can absorb, and how does it compare with its neighbours and peers, 2000 to 2023?**

Fifteen ECOWAS states, four peer economies (Kenya, South Africa, India, Brazil)
and two aggregates (Sub-Saharan Africa, World). Eleven indicators from two public
sources. Every number traces back to a saved download.

## What the analysis finds

Three results, all reproducible from `reports/findings.md`:

1. **Nigeria is last in ECOWAS on survival, without being last on spending.**
   15th of 15 on under-5 mortality and 15th of 15 on maternal mortality, while
   total health spending per head (US$67) sits near the regional median
   (US$65). The outlier is fiscal effort: government health spending is 0.6% of
   GDP against an ECOWAS median of 1.25% and a world figure of 6.1%.

2. **The problem is slow progress, not a sudden transition.** Under-5 mortality
   fell 33.8% in Nigeria between 2000 and 2019, while 18 of 18 comparators
   reduced theirs faster, at a median of 53.2%.

3. **Premature NCD mortality is not surging in Nigeria.** It fell 21.6% to 2019,
   in step with everything else, which is why the gap between child and adult
   mortality is the smallest in the comparison rather than the largest. The
   popular "NCDs are overtaking" story is not what this data shows.

## Dashboard

Six views: Overview, Trends, Ranking in ECOWAS, Spending and survival, Data
quality, Method.

```bash
streamlit run dashboard/app.py
```

Then open http://localhost:8501.

## Reproducing it

```bash
python -m pip install -r requirements.txt

python -m src.fetch        # download 11 indicators to data/raw (needs internet)
python -m src.build_db     # parse, check and load into data/health.db
python -m src.analysis     # write reports/tables, reports/figures, findings.md

python -m pytest -q        # 11 tests, offline
streamlit run dashboard/app.py
```

`python -m src.fetch --offline` verifies the cache without touching the network.

## Structure

```
src/config.py       countries, indicators, study window, paths
src/fetch.py        downloads raw JSON, with retries and a manifest
src/build_db.py     parses raw JSON, flags data quality, loads SQLite
src/analysis.py     comparisons, figures, and reports/findings.md
sql/01_schema.sql   database schema
sql/02_latest_values.sql      most recent value per country and indicator
sql/03_change_over_time.sql   first-to-last change, with pct change
sql/04_coverage.sql           how complete each indicator is
dashboard/app.py    Streamlit dashboard reading the database directly
tests/              focused tests on the parts that could quietly be wrong
```

## Data

| Source | Indicators |
|---|---|
| World Bank, World Development Indicators | Life expectancy, under-5 mortality, maternal mortality, health spending per head, government health spending, physicians per 1,000, DPT coverage, population 65+, urban share |
| WHO Global Health Observatory | Premature NCD mortality probability (ages 30-70), adult obesity prevalence |

Both APIs are public and free. Raw responses are saved with a fetch timestamp
and the source URL in `data/raw/manifest.json`, so any figure can be traced to a
specific download.

## Decisions worth knowing

- **Latest year, not a fixed year.** Comparisons use each indicator's latest
  reported year; comparison groups are read at that year or the nearest earlier
  one, and the year used is recorded in the tables.
- **Trends end in 2019.** WHO's NCD estimates for 2020-2023 still shift with
  model revision, so a 2023 endpoint mixes real change with revision noise. The
  2023 figure is shown beside it so the choice is visible rather than hidden.
- **Nothing is imputed or deleted.** Missing values are counted and reported.
  Impossible values are flagged, not removed, because a percentage above 100 is
  usually a units problem worth a human look.
- **No ranking without a direction.** Urban population and population aged 65+
  are drivers, not outcomes, so they are never ranked.

## Limits

National aggregates hide variation between states, incomes and facilities. The
data shows how much was spent, never how well. The spending correlation is
co-movement across countries, not an effect size, and this project makes no
causal claim.

## Tests

`tests/test_pipeline.py` covers the failure modes that would otherwise pass
silently: null values, out-of-window years, unknown countries, duplicate rows,
impossible values, missing-year detection, ranking suppression, small-number
formatting, and the saved SQL queries running against a small fixture database.

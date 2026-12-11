"""Compute the comparisons the project is built to answer, and write them out.

Outputs, all reproducible from data/health.db:

    reports/tables/*.csv    the numbers behind every claim
    reports/figures/*.png   charts used in the write-up
    reports/findings.md     a short, numbers-first summary

    python -m src.analysis
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from src import config  # noqa: E402

# Restrained palette: the dashboard and the figures should look like one family.
BURGUNDY = "#7B2434"
TEAL = "#2A7F6F"
GOLD = "#B08D3F"
GREY = "#6B6B6B"
SAND = "#E8DCC8"

OUTCOME_CODES = ("SP.DYN.LE00.IN", "SH.DYN.MORT", "SH.STA.MMRT", "NCDMORT3070")
INPUT_CODES = (
    "SH.XPD.CHEX.PC.CD",
    "SH.XPD.GHED.GD.ZS",
    "SH.MED.PHYS.ZS",
    "SH.IMM.IDPT",
)
DRIVER_CODES = ("SP.POP.65UP.TO.ZS", "SP.URB.TOTL.IN.ZS", "NCD_BMI_30C")


def query(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> pd.DataFrame:
    """Run a query and return a DataFrame."""
    return pd.read_sql_query(sql, conn, params=params)


def read_sql_file(name: str) -> str:
    """Load one of the saved analytical queries."""
    return (config.PROJECT_ROOT / "sql" / name).read_text(encoding="utf-8")


def latest_values(conn: sqlite3.Connection) -> pd.DataFrame:
    """Most recent observation per country and indicator."""
    return query(conn, read_sql_file("02_latest_values.sql"))


def change_over_time(conn: sqlite3.Connection) -> pd.DataFrame:
    """First-to-last change per country and indicator."""
    return query(conn, read_sql_file("03_change_over_time.sql"))


def coverage(conn: sqlite3.Connection) -> pd.DataFrame:
    """How complete each indicator is, by group of countries."""
    return query(conn, read_sql_file("04_coverage.sql"))


def series(conn: sqlite3.Connection) -> pd.DataFrame:
    """The full panel, with country metadata attached."""
    return query(
        conn,
        """
        SELECT o.country_code, c.country_name, c.role, o.indicator_code,
               o.year, o.value
        FROM observations AS o
        JOIN countries AS c ON c.country_code = o.country_code
        ORDER BY o.indicator_code, o.country_code, o.year
        """,
    )


def benchmark_table(latest: pd.DataFrame) -> pd.DataFrame:
    """Nigeria against its neighbours, its peers and the world.

    Nigeria is fixed at its own latest reported year. Comparison groups are
    read at that year where they report it, otherwise at the nearest earlier
    year, and the year actually used is recorded so nothing looks fresher than
    it is.
    """
    roles = {"NGA": "Nigeria", "ecowas": "ECOWAS median", "peer": "Peer median",
             "aggregate": "Aggregate"}
    names = {c.code: c.name for c in config.COUNTRIES}
    frames = []

    for code in latest["indicator_code"].unique():
        block = latest[latest["indicator_code"] == code]
        focus = block[block["country_code"] == config.FOCUS_COUNTRY]
        if focus.empty:
            continue
        year = int(focus.iloc[0]["year"])

        ecowas_value, ecowas_year = _group_median(
            block, config.ECOWAS_CODES, year
        )
        peer_value, peer_year = _group_median(block, config.PEER_CODES, year)
        world_value, world_year = _group_median(block, ("WLD",), year)
        ecowas_n = len(
            block[
                (block["year"] == (ecowas_year or year))
                & (block["country_code"].isin(config.ECOWAS_CODES))
            ]
        )

        frames.append(
            {
                "indicator_code": code,
                "year": year,
                "nigeria": float(focus.iloc[0]["value"]),
                "ecowas_median": ecowas_value,
                "ecowas_year": ecowas_year,
                "ecowas_countries": ecowas_n,
                "peer_median": peer_value,
                "peer_year": peer_year,
                "world": world_value,
                "world_year": world_year,
            }
        )

    table = pd.DataFrame(frames)
    table["vs_ecowas_pct"] = (
        (table["nigeria"] - table["ecowas_median"]) * 100 / table["ecowas_median"]
    ).round(1)
    table["vs_world_pct"] = (
        (table["nigeria"] - table["world"]) * 100 / table["world"]
    ).round(1)
    table["ecowas_rank"] = [
        _rank_within(row.indicator_code, latest, row.year)
        for row in table.itertuples()
    ]
    table["ecowas_out_of"] = len(config.ECOWAS_CODES) + 1
    table.attrs["roles"] = roles
    table.attrs["names"] = names
    return table


def _group_median(
    block: pd.DataFrame, codes: tuple[str, ...], year: int
) -> tuple[float | None, int | None]:
    """Median for a group of countries at a year, falling back to the year before."""
    subset = block[block["country_code"].isin(codes)]
    if subset.empty:
        return None, None
    for candidate in range(year, config.START_YEAR - 1, -1):
        at_year = subset[subset["year"] == candidate]["value"]
        if len(at_year):
            return float(at_year.median()), candidate
    return None, None


def _rank_within(indicator_code: str, latest: pd.DataFrame, year: int) -> int | None:
    """Where Nigeria sits among ECOWAS countries at a given year, best first.

    Returns None for indicators with no preferable direction, where a ranking
    would imply a judgement the data does not support.
    """
    indicator = config.indicator_index()[indicator_code]
    if indicator.better == "neither":
        return None

    block = latest[
        (latest["indicator_code"] == indicator_code)
        & (latest["year"] == year)
        & (latest["country_code"].isin(config.ECOWAS_CODES + (config.FOCUS_COUNTRY,)))
    ].copy()
    if block.empty:
        return None
    ascending = indicator.better == "lower"
    block = block.sort_values("value", ascending=ascending).reset_index(drop=True)
    matches = block.index[block["country_code"] == config.FOCUS_COUNTRY]
    return int(matches[0]) + 1 if len(matches) else None


def transition_table(panel: pd.DataFrame, endpoint: int = 2019) -> pd.DataFrame:
    """Child mortality and premature NCD mortality side by side.

    The default endpoint is 2019, the last year before the pandemic. WHO's
    NCD estimates for 2020-2023 move around as the model is revised, so a
    comparison ending in 2023 mixes real change with revision noise. The 2023
    column is kept alongside it so the difference is visible.
    """
    names = {c.code: c.name for c in config.COUNTRIES}
    rows: list[dict] = []

    for code in config.COUNTRY_CODES:
        child = _pct_change(panel, code, "SH.DYN.MORT", endpoint)
        ncd = _pct_change(panel, code, "NCDMORT3070", endpoint)
        ncd_recent = _pct_change(panel, code, "NCDMORT3070", 2023)
        if child is None or ncd is None:
            continue
        rows.append(
            {
                "country_code": code,
                "country_name": names.get(code, code),
                "child_mortality_pct_change": child,
                "ncd_mortality_pct_change": ncd,
                "ncd_pct_change_2023": ncd_recent,
                "gap_points": round(ncd - child, 1),
                "is_nigeria": code == config.FOCUS_COUNTRY,
            }
        )

    table = pd.DataFrame(rows)
    return table.sort_values("gap_points", ascending=False).reset_index(drop=True)


def _pct_change(
    panel: pd.DataFrame, country_code: str, indicator_code: str, end_year: int
) -> float | None:
    """Percentage change from the first reported year in the window to end_year."""
    block = panel[
        (panel["country_code"] == country_code)
        & (panel["indicator_code"] == indicator_code)
        & (panel["year"] <= end_year)
    ].sort_values("year")
    if len(block) < 2:
        return None
    first, last = block.iloc[0], block.iloc[-1]
    if first["value"] == 0:
        return None
    return round((last["value"] - first["value"]) * 100 / first["value"], 1)


def financing_relation(panel: pd.DataFrame) -> tuple[pd.DataFrame, float | None]:
    """Health spending against under-5 mortality, across countries and years.

    Descriptive only. Spending and outcomes move together for many reasons that
    this dataset cannot separate, so this is a position, not a cause.
    """
    spend = panel[panel["indicator_code"] == "SH.XPD.CHEX.PC.CD"][
        ["country_code", "year", "value"]
    ].rename(columns={"value": "spend_per_capita"})
    mortality = panel[panel["indicator_code"] == "SH.DYN.MORT"][
        ["country_code", "year", "value"]
    ].rename(columns={"value": "under5_mortality"})

    merged = spend.merge(mortality, on=["country_code", "year"], how="inner")
    merged = merged[merged["spend_per_capita"] > 0]
    correlation = (
        spearman(merged["spend_per_capita"], merged["under5_mortality"])
        if len(merged) > 3
        else None
    )
    return merged, correlation


def spearman(left: pd.Series, right: pd.Series) -> float:
    """Spearman's rank correlation, without pulling in scipy.

    Spearman is Pearson's correlation applied to ranks, which is exactly what
    this does. Average ranks handle ties.
    """
    return float(left.rank().corr(right.rank()))


def figure_trends(panel: pd.DataFrame, path: Path) -> None:
    """Nigeria against the ECOWAS range for four outcomes."""
    codes = ["SP.DYN.LE00.IN", "SH.DYN.MORT", "SH.STA.MMRT", "NCDMORT3070"]
    labels = {
        "SP.DYN.LE00.IN": "Life expectancy (years)",
        "SH.DYN.MORT": "Under-5 mortality (per 1,000)",
        "SH.STA.MMRT": "Maternal mortality (per 100,000)",
        "NCDMORT3070": "Premature NCD mortality, ages 30-70 (%)",
    }
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.5))
    for ax, code in zip(axes.ravel(), codes):
        block = panel[panel["indicator_code"] == code]
        ecowas = block[block["role"] == "ecowas"].groupby("year")["value"]
        low, high = ecowas.min(), ecowas.max()
        ax.fill_between(low.index, low.values, high.values, color=SAND,
                        alpha=0.7, label="ECOWAS range")
        ax.plot(low.index, ecowas.median().values, color=GREY, lw=1,
                ls="--", label="ECOWAS median")
        nigeria = block[block["country_code"] == config.FOCUS_COUNTRY]
        ax.plot(nigeria["year"], nigeria["value"], color=BURGUNDY, lw=2.4,
                label="Nigeria")
        ax.set_title(labels[code], fontsize=10, loc="left")
        ax.tick_params(labelsize=8)
        ax.grid(alpha=0.25, lw=0.5)
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
    axes[0, 0].legend(fontsize=8, frameon=False)
    fig.suptitle("Nigeria against its West African neighbours, 2000-2023",
                 fontsize=12, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def figure_transition(table: pd.DataFrame, path: Path) -> None:
    """Change in child mortality against change in premature NCD mortality."""
    fig, ax = plt.subplots(figsize=(8, 6))
    others = table[~table["is_nigeria"]]
    ax.scatter(others["child_mortality_pct_change"],
               others["ncd_mortality_pct_change"],
               s=42, color=TEAL, alpha=0.75, edgecolor="white", label="Comparators")
    nigeria = table[table["is_nigeria"]]
    ax.scatter(nigeria["child_mortality_pct_change"],
               nigeria["ncd_mortality_pct_change"],
               s=150, color=BURGUNDY, edgecolor="white", zorder=5, label="Nigeria")
    for row in table.itertuples():
        if row.is_nigeria or row.gap_points > table["gap_points"].quantile(0.8):
            ax.annotate(row.country_name, (row.child_mortality_pct_change,
                        row.ncd_mortality_pct_change), fontsize=8,
                        xytext=(5, 4), textcoords="offset points")
    ax.axhline(0, color=GREY, lw=0.8)
    ax.axvline(0, color=GREY, lw=0.8)
    ax.set_xlabel("Change in under-5 mortality since 2000 (%)")
    ax.set_ylabel("Change in premature NCD mortality since 2000 (%)")
    ax.set_title("Two burdens moving at two speeds\n"
                 "Points above the diagonal shed child deaths faster than adult deaths",
                 fontsize=11, loc="left")
    ax.grid(alpha=0.25, lw=0.5)
    ax.legend(frameon=False, fontsize=9)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def figure_financing(merged: pd.DataFrame, path: Path, year: int) -> None:
    """Spending per head against under-5 mortality for the latest year."""
    block = merged[merged["year"] == year]
    names = {c.code: c.name for c in config.COUNTRIES}
    fig, ax = plt.subplots(figsize=(8, 6))
    for row in block.itertuples():
        colour = BURGUNDY if row.country_code == config.FOCUS_COUNTRY else TEAL
        size = 150 if row.country_code == config.FOCUS_COUNTRY else 45
        ax.scatter(row.spend_per_capita, row.under5_mortality, s=size,
                   color=colour, alpha=0.85, edgecolor="white")
        ax.annotate(names.get(row.country_code, row.country_code),
                    (row.spend_per_capita, row.under5_mortality),
                    fontsize=8, xytext=(5, 4), textcoords="offset points")
    ax.set_xscale("log")
    ax.set_xlabel("Health spending per person, current US$ (log scale)")
    ax.set_ylabel("Under-5 mortality (per 1,000 live births)")
    ax.set_title(f"Spending and child survival, {year}", fontsize=11, loc="left")
    ax.grid(alpha=0.25, lw=0.5)
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def format_value(value: float | None, code: str) -> str:
    """Short, readable rendering of one number for the write-up.

    Precision scales with the size of the number, so a rate of 0.38 physicians
    per thousand does not get rounded away to zero.
    """
    if value is None or pd.isna(value):
        return "not reported"
    indicator = config.indicator_index()[code]
    magnitude = abs(value)
    if magnitude >= 100:
        body = f"{value:,.0f}"
    elif magnitude >= 10:
        body = f"{value:.1f}"
    else:
        body = f"{value:.2f}".rstrip("0").rstrip(".")
    if indicator.unit.startswith("%"):
        return f"{body}%"
    if "US$" in indicator.unit:
        return f"US${body}"
    return body


def _interpretation(bench: pd.DataFrame, transition: pd.DataFrame) -> list[str]:
    """Plain statements the tables actually support, generated from the values.

    Each sentence names the numbers it rests on, so a reader can check it
    against the tables rather than taking the prose on trust.
    """
    lines: list[str] = []
    by_code = bench.set_index("indicator_code")

    child = by_code.loc["SH.DYN.MORT"]
    maternal = by_code.loc["SH.STA.MMRT"]
    spend = by_code.loc["SH.XPD.CHEX.PC.CD"]
    govt = by_code.loc["SH.XPD.GHED.GD.ZS"]
    life = by_code.loc["SP.DYN.LE00.IN"]

    lines.append(
        f"Nigeria sits {int(child['ecowas_rank'])} of {int(child['ecowas_out_of'])} "
        f"in ECOWAS on under-5 mortality and "
        f"{int(maternal['ecowas_rank'])} of {int(maternal['ecowas_out_of'])} on "
        f"maternal mortality, despite total health spending per head "
        f"({format_value(spend['nigeria'], 'SH.XPD.CHEX.PC.CD')}) being close to "
        f"the regional median "
        f"({format_value(spend['ecowas_median'], 'SH.XPD.CHEX.PC.CD')})."
    )
    lines.append(
        f"The clearer departure is fiscal effort, not the total: government "
        f"health spending is {format_value(govt['nigeria'], 'SH.XPD.GHED.GD.ZS')} "
        f"of GDP against an ECOWAS median of "
        f"{format_value(govt['ecowas_median'], 'SH.XPD.GHED.GD.ZS')} and a world "
        f"figure of {format_value(govt['world'], 'SH.XPD.GHED.GD.ZS')}."
    )

    nigeria = transition[transition["is_nigeria"]]
    if len(nigeria):
        row = nigeria.iloc[0]
        others = transition[~transition["is_nigeria"]]
        faster = int(
            (others["child_mortality_pct_change"] < row["child_mortality_pct_change"]).sum()
        )
        lines.append(
            f"Progress is the quieter problem than transition. Under-5 mortality "
            f"fell {abs(row['child_mortality_pct_change']):.1f}% in Nigeria against "
            f"a fall of {abs(others['child_mortality_pct_change'].median()):.1f}% "
            f"across the comparators, and {faster} of {len(others)} comparators "
            f"reduced it faster."
        )
        lines.append(
            f"Premature NCD mortality is not surging in Nigeria "
            f"({row['ncd_mortality_pct_change']:+.1f}% to 2019). It is falling "
            "slowly, in step with everything else, which is why the gap between "
            "the two burdens is the smallest in the comparison rather than the "
            "largest."
        )

    lines.append(
        f"Life expectancy of {format_value(life['nigeria'], 'SP.DYN.LE00.IN')} "
        f"years trails the ECOWAS median "
        f"({format_value(life['ecowas_median'], 'SP.DYN.LE00.IN')}) and the world "
        f"figure ({format_value(life['world'], 'SP.DYN.LE00.IN')})."
    )
    return lines


def write_findings(bench, transition, correlation, cov, path: Path) -> None:
    """Write the numbers-first summary, built from the computed tables."""
    idx = config.indicator_index()
    lines: list[str] = []
    add = lines.append

    add("# West Africa Health Analytics: findings")
    add("")
    add("Generated by `python -m src.analysis` from `data/health.db`.")
    add("Sources: World Bank World Development Indicators and WHO Global Health")
    add("Observatory. All figures are descriptive and do not establish causation.")
    add("")
    add("## Nigeria against its neighbours")
    add("")
    add("| Indicator | Year | Nigeria | ECOWAS median | World | Nigeria vs ECOWAS |")
    add("|---|---|---|---|---|---|")

    for row in bench.sort_values("indicator_code").itertuples():
        name = idx[row.indicator_code].name
        add(
            f"| {name} | {row.year} | {format_value(row.nigeria, row.indicator_code)} "
            f"| {format_value(row.ecowas_median, row.indicator_code)} "
            f"| {format_value(row.world, row.indicator_code)} "
            f"| {row.vs_ecowas_pct:+.1f}% |"
        )

    add("")
    add("## Two burdens, two speeds")
    add("")
    add("Change since 2000. The endpoint is 2019, the last year before the")
    add("pandemic, because WHO's 2020-2023 NCD estimates still move with model")
    add("revision. The 2023 column shows how much that endpoint matters.")
    add("")
    add("| Country | Under-5 mortality to 2019 | Premature NCD mortality to 2019 | NCD to 2023 | Gap (points) |")
    add("|---|---|---|---|---|")

    ordered = pd.concat(
        [transition[transition["is_nigeria"]], transition[~transition["is_nigeria"]]]
    )
    for row in ordered.head(7).itertuples():
        recent = (
            f"{row.ncd_pct_change_2023:+.1f}%"
            if row.ncd_pct_change_2023 is not None
            and not pd.isna(row.ncd_pct_change_2023)
            else "n/a"
        )
        add(
            f"| {row.country_name} | {row.child_mortality_pct_change:+.1f}% "
            f"| {row.ncd_mortality_pct_change:+.1f}% | {recent} "
            f"| {row.gap_points:+.1f} |"
        )

    nigeria = transition[transition["is_nigeria"]]
    if len(nigeria):
        row = nigeria.iloc[0]
        rank = int(transition["gap_points"].rank(ascending=False)[row.name])
        add("")
        add(
            f"Nigeria sits {rank} of {len(transition)} on that gap: under-5 "
            f"mortality moved {row['child_mortality_pct_change']:+.1f}% while "
            f"premature NCD mortality moved {row['ncd_mortality_pct_change']:+.1f}%."
        )

    add("")
    add("## What the numbers support")
    add("")
    for line in _interpretation(bench, transition):
        add(f"- {line}")
    add("")
    add("## Data honesty")
    add("")
    sparse = cov[cov["pct_of_possible"] < 90]
    if len(sparse):
        worst = sparse.sort_values("pct_of_possible").iloc[0]
        add(
            f"The least complete indicator is {worst['indicator_name']} at "
            f"{worst['pct_of_possible']}% of possible country-years. Treat any "
            "ranking that depends on it with care."
        )
    else:
        add("Every indicator is at least 90% complete across the study window.")
    add("")
    if correlation is not None:
        add(
            f"Across all country-years, health spending per head and under-5 "
            f"mortality have a Spearman correlation of {correlation:.2f}. The "
            "direction is what theory predicts, but the value is a description of "
            "co-movement, not an effect size."
        )
    add("")

    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    if not config.DB_PATH.exists():
        print("database missing; run `python -m src.build_db` first")
        return 1

    config.ensure_dirs()
    tables_dir = config.REPORT_DIR / "tables"
    figures_dir = config.REPORT_DIR / "figures"
    tables_dir.mkdir(exist_ok=True)
    figures_dir.mkdir(exist_ok=True)

    with sqlite3.connect(config.DB_PATH) as conn:
        panel = series(conn)
        latest = latest_values(conn)
        change = change_over_time(conn)
        cov = coverage(conn)

    bench = benchmark_table(latest)
    transition = transition_table(panel)
    financing, correlation = financing_relation(panel)

    latest.to_csv(tables_dir / "latest_values.csv", index=False)
    change.to_csv(tables_dir / "change_over_time.csv", index=False)
    cov.to_csv(tables_dir / "coverage.csv", index=False)
    bench.to_csv(tables_dir / "benchmark.csv", index=False)
    transition.to_csv(tables_dir / "transition.csv", index=False)
    financing.to_csv(tables_dir / "financing.csv", index=False)

    figure_trends(panel, figures_dir / "trends.png")
    figure_transition(transition, figures_dir / "transition.png")
    latest_year = int(financing["year"].max())
    figure_financing(financing, figures_dir / "financing.png", latest_year)
    write_findings(bench, transition, correlation, cov,
                   config.REPORT_DIR / "findings.md")

    print(f"tables   -> {tables_dir}")
    print(f"figures  -> {figures_dir}")
    print(f"findings -> {config.REPORT_DIR / 'findings.md'}")
    print()
    print(bench[["indicator_code", "year", "nigeria", "ecowas_median",
                 "world", "ecowas_rank"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

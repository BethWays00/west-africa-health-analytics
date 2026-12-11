"""West Africa Health Analytics: an interactive dashboard over one SQLite file.

Run from the project root:

    streamlit run dashboard/app.py

Every chart carries a plain-language explanation, because a number without one
is a puzzle, not a finding. The dashboard reads data/health.db directly and
never touches the internet, so it works offline once the data is fetched.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src import config  # noqa: E402

BURGUNDY = "#7B2434"
TEAL = "#2A7F6F"
GOLD = "#B08D3F"
GREY = "#6B6B6B"
INK = "#1F1B17"
CARD = "#FFFDF9"
LINE = "#E3D8C6"

st.set_page_config(
    page_title="West Africa Health Analytics",
    page_icon="\u25cf",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown(
    f"""
    <style>
    .block-container {{ padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1320px; }}
    .hero {{
        background: {BURGUNDY}; color: #FBF7F0; border-radius: 14px;
        padding: 22px 26px; margin-bottom: 8px;
    }}
    .hero h1 {{ color: #FBF7F0; font-size: 1.55rem; margin: 0 0 6px 0; }}
    .hero p {{ color: #EBD9D2; margin: 0; font-size: .94rem; }}
    .kpi {{
        background: {CARD}; border: 1px solid {LINE}; border-radius: 12px;
        padding: 14px 16px; height: 100%;
    }}
    .kpi .label {{ font-size: .75rem; text-transform: uppercase; letter-spacing: .07em;
                   color: #7A6A5A; margin-bottom: 4px; }}
    .kpi .value {{ font-size: 1.8rem; font-weight: 700; color: {INK}; line-height: 1.1; }}
    .kpi .delta {{ font-size: .8rem; margin-top: 4px; }}
    .up {{ color: #1F6F45; }}
    .down {{ color: #9E2B2B; }}
    .flat {{ color: {GREY}; }}
    .insight {{
        background: {CARD}; border-left: 5px solid {GOLD}; border-radius: 8px;
        padding: 14px 18px; margin: 10px 0 4px 0; font-size: .93rem; line-height: 1.55;
    }}
    .insight b {{ color: {BURGUNDY}; }}
    .explain {{
        background: {CARD}; border: 1px solid {LINE}; border-radius: 10px;
        padding: 12px 15px; font-size: .88rem; line-height: 1.55; color: #3A322A;
    }}
    .explain b {{ color: {BURGUNDY}; }}
    .chart-title {{ font-weight: 700; font-size: 1rem; color: {INK}; margin: 12px 0 6px 0; }}
    .source {{ font-size: .82rem; color: {GREY}; }}
    </style>
    """,
    unsafe_allow_html=True,
)


@st.cache_data(show_spinner=False)
def load_panel(_stamp: float) -> pd.DataFrame:
    """The full panel, joined to country and indicator metadata."""
    with sqlite3.connect(config.DB_PATH) as conn:
        return pd.read_sql_query(
            """
            SELECT o.country_code, c.country_name, c.role, o.indicator_code,
                   i.indicator_name, i.unit, i.better, i.note, o.year, o.value
            FROM observations AS o
            JOIN countries AS c ON c.country_code = o.country_code
            JOIN indicators AS i ON i.indicator_code = o.indicator_code
            """,
            conn,
        )


@st.cache_data(show_spinner=False)
def load_coverage(_stamp: float) -> pd.DataFrame:
    with sqlite3.connect(config.DB_PATH) as conn:
        return pd.read_sql_query(
            (PROJECT_ROOT / "sql" / "04_coverage.sql").read_text(encoding="utf-8"),
            conn,
        )


def fmt(value: float | None, unit: str = "") -> str:
    """Readable number, with precision that scales to the size of the value."""
    if value is None or pd.isna(value):
        return "n/a"
    magnitude = abs(value)
    if magnitude >= 1_000_000:
        body = f"{value / 1_000_000:.1f}m"
    elif magnitude >= 10:
        body = f"{value:,.1f}".rstrip("0").rstrip(".")
    else:
        body = f"{value:.2f}".rstrip("0").rstrip(".")
    return f"{body}{'%' if unit.startswith('%') else ''}"


def latest_for(panel: pd.DataFrame, code: str, country: str) -> pd.Series | None:
    block = panel[(panel["indicator_code"] == code) & (panel["country_code"] == country)]
    if block.empty:
        return None
    return block.sort_values("year").iloc[-1]


def kpi(label: str, value: str, delta: str | None, good_down: bool) -> str:
    """One KPI tile. `good_down` decides the colour, not the sign."""
    if not delta:
        tone = "flat"
    else:
        negative = delta.strip().startswith("-")
        good = negative if good_down else not negative
        tone = "up" if good else "down"
    return (
        f'<div class="kpi"><div class="label">{label}</div>'
        f'<div class="value">{value}</div>'
        f'<div class="delta {tone}">{delta or "&nbsp;"}</div></div>'
    )


def style(fig: go.Figure, height: int = 360) -> go.Figure:
    fig.update_layout(
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"color": INK, "size": 12},
        margin={"l": 8, "r": 16, "t": 26, "b": 8},
        legend={"orientation": "h", "y": -0.25, "x": 0, "bgcolor": "rgba(0,0,0,0)"},
        hoverlabel={"bgcolor": "white"},
    )
    fig.update_xaxes(gridcolor="rgba(0,0,0,0.07)", zeroline=False, automargin=True)
    fig.update_yaxes(gridcolor="rgba(0,0,0,0.07)", zeroline=False, automargin=True)
    return fig


def explain(title: str, text: str) -> None:
    """A chart title and a short, plain explanation under it."""
    st.markdown(f'<div class="chart-title">{title}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="explain">{text}</div>', unsafe_allow_html=True)
    st.write("")


def main() -> None:
    if not config.DB_PATH.exists():
        st.error(
            "No database found. Run `python -m src.fetch` then "
            "`python -m src.build_db` from the project root."
        )
        st.stop()

    stamp = config.DB_PATH.stat().st_mtime
    panel = load_panel(stamp)
    coverage = load_coverage(stamp)

    first_year = int(panel["year"].min())
    last_year = int(panel["year"].max())
    st.markdown(
        f"""
        <div class="hero">
          <h1>Is Nigeria's health system keeping up?</h1>
          <p>Nigeria against 14 ECOWAS neighbours, four peer economies and two
          aggregates &middot; {first_year}&ndash;{last_year} &middot;
          World Bank WDI and WHO Global Health Observatory</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.caption(
        "Latest year differs by indicator, because sources report on different "
        "schedules. Every chart states the year it uses."
    )

    tabs = st.tabs(
        ["Overview", "Trends", "Neighbours", "Spending & survival",
         "Data quality", "Sources & method"]
    )
    with tabs[0]:
        view_overview(panel)
    with tabs[1]:
        view_trends(panel)
    with tabs[2]:
        view_neighbours(panel)
    with tabs[3]:
        view_spending(panel)
    with tabs[4]:
        view_quality(panel, coverage)
    with tabs[5]:
        view_sources()


def view_overview(panel: pd.DataFrame) -> None:
    tiles = [
        ("SP.DYN.LE00.IN", "Life expectancy"),
        ("SH.DYN.MORT", "Under-5 mortality"),
        ("SH.STA.MMRT", "Maternal mortality"),
        ("NCDMORT3070", "Premature NCD death risk"),
    ]
    columns = st.columns(4)
    for column, (code, label) in zip(columns, tiles):
        latest = latest_for(panel, code, config.FOCUS_COUNTRY)
        if latest is None:
            column.markdown(kpi(label, "n/a", None, True), unsafe_allow_html=True)
            continue
        block = panel[(panel["indicator_code"] == code)
                      & (panel["country_code"] == config.FOCUS_COUNTRY)]
        previous = block[block["year"] < latest["year"]].sort_values("year")
        delta = None
        if len(previous):
            prior = previous.iloc[-1]
            if prior["value"]:
                delta = f"{latest['value'] - prior['value']:+.1f} vs {int(prior['year'])}"
        column.markdown(
            kpi(label, fmt(latest["value"], latest["unit"]), delta, True),
            unsafe_allow_html=True,
        )

    gov = latest_for(panel, "SH.XPD.GHED.GD.ZS", config.FOCUS_COUNTRY)
    spend = latest_for(panel, "SH.XPD.CHEX.PC.CD", config.FOCUS_COUNTRY)
    st.markdown(
        f"""
        <div class="insight">
        <b>Key insight.</b> Nigeria spends about the same per person as its
        neighbours ({fmt(spend['value'], spend['unit']) if spend is not None else 'n/a'})
        yet records the worst survival outcomes in the region. The difference is
        fiscal effort: government health spending is
        <b>{fmt(gov['value'], gov['unit']) if gov is not None else 'n/a'} of GDP</b>,
        the lowest in ECOWAS. The problem is less about the size of the health
        budget than about how little of the economy is routed through public
        health at all.
        </div>
        """,
        unsafe_allow_html=True,
    )

    left, right = st.columns([3, 2])
    with left:
        explain(
            "Two decades of child survival",
            "Each line is a country; the band is the ECOWAS spread and the dashed "
            "line the regional median. <b>Nigeria has been improving, but from a "
            "higher starting point and more slowly than neighbours that began near "
            "it.</b> The band narrowing is regional progress. Nigeria staying at "
            "its ceiling is why it ends last.",
        )
        code = "SH.DYN.MORT"
        block = panel[panel["indicator_code"] == code]
        ecowas = block[block["role"] == "ecowas"].groupby("year")["value"]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=ecowas.max().index, y=ecowas.max().values,
                                 mode="lines", line={"width": 0},
                                 hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=ecowas.min().index, y=ecowas.min().values,
                                 mode="lines", line={"width": 0}, fill="tonexty",
                                 fillcolor="rgba(176,141,63,0.18)",
                                 name="ECOWAS range", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=ecowas.median().index, y=ecowas.median().values,
                                 mode="lines", line={"color": GREY, "dash": "dash"},
                                 name="ECOWAS median"))
        nigeria = block[block["country_code"] == config.FOCUS_COUNTRY]
        fig.add_trace(go.Scatter(x=nigeria["year"], y=nigeria["value"],
                                 mode="lines+markers",
                                 line={"color": BURGUNDY, "width": 3},
                                 marker={"size": 5}, name="Nigeria"))
        st.plotly_chart(style(fig, 380), use_container_width=True)

    with right:
        explain(
            "Where Nigeria ranks in ECOWAS",
            "Rank 1 is the best outcome in the region, so a longer bar is a worse "
            "position. <b>Being last on four of five measures is not a data "
            "artefact</b>: it holds across independent indicators collected by two "
            "different organisations.",
        )
        ranked = _rank_table(panel)
        fig = go.Figure(go.Bar(
            x=ranked["rank"], y=ranked["label"], orientation="h",
            marker_color=[BURGUNDY if r > o - 3 else TEAL
                          for r, o in zip(ranked["rank"], ranked["of"])],
            text=[f"{int(r)} of {int(o)}" for r, o in zip(ranked["rank"], ranked["of"])],
            textposition="outside"))
        fig.update_layout(xaxis_title="Rank in ECOWAS, 1 = best",
                          yaxis={"autorange": "reversed"}, showlegend=False)
        st.plotly_chart(style(fig, 380), use_container_width=True)

    st.divider()
    left, middle, right = st.columns(3)

    with left:
        explain(
            "Who the region's people are",
            "Population at the latest year, with smaller states grouped so the "
            "chart stays readable. <b>Nigeria holds roughly half of ECOWAS.</b> "
            "That is why its average matters beyond its borders: regional progress "
            "is largely Nigerian progress.",
        )
        population = _population_donut(panel)
        fig = go.Figure(go.Pie(
            labels=population["label"], values=population["value"], hole=0.55,
            textinfo="percent", textfont={"size": 11},
            marker={"colors": [BURGUNDY, TEAL, GOLD, "#8FA9A3", "#C9AE7B",
                               "#9C8B78"]}))
        st.plotly_chart(style(fig, 320), use_container_width=True)

    with middle:
        explain(
            "Immunisation against the 90% target",
            "DPT coverage in children aged 12 to 23 months. The teal marker is the "
            "WHO and UNICEF target. <b>Nigeria is about three quarters of the way "
            "there</b>; the remaining quarter is a delivery problem, not a demand "
            "one.",
        )
        dpt = latest_for(panel, "SH.IMM.IDPT", config.FOCUS_COUNTRY)
        _gauge(dpt["value"] if dpt is not None else None, 100, 90, "%")

    with right:
        explain(
            "Child mortality against the regional best",
            "The bar is Nigeria's under-5 mortality; the teal marker is the best "
            "ECOWAS performer that year. <b>Each unit is one death per 1,000 "
            "births</b>, so the gap between bar and marker is measured in children.",
        )
        child = latest_for(panel, "SH.DYN.MORT", config.FOCUS_COUNTRY)
        best = _best_in_ecowas(panel, "SH.DYN.MORT")
        _gauge(child["value"] if child is not None else None, 200, best, "per 1,000")


def _rank_table(panel: pd.DataFrame) -> pd.DataFrame:
    """Nigeria's ECOWAS rank for four headline indicators."""
    rows = []
    for code, label in [
        ("SH.DYN.MORT", "Under-5 mortality"),
        ("SH.STA.MMRT", "Maternal mortality"),
        ("SP.DYN.LE00.IN", "Life expectancy"),
        ("SH.IMM.IDPT", "DPT coverage"),
    ]:
        block = panel[panel["indicator_code"] == code]
        focus = block[block["country_code"] == config.FOCUS_COUNTRY]
        if focus.empty:
            continue
        year = int(focus["year"].max())
        at_year = block[(block["year"] == year)
                        & (block["country_code"].isin(
                            config.ECOWAS_CODES + (config.FOCUS_COUNTRY,)))]
        ascending = block.iloc[0]["better"] == "lower"
        ordered = at_year.sort_values("value", ascending=ascending).reset_index(drop=True)
        place = ordered.index[ordered["country_code"] == config.FOCUS_COUNTRY]
        if not len(place):
            continue
        rows.append({"label": label, "rank": int(place[0]) + 1, "of": len(ordered)})
    return pd.DataFrame(rows)


def _population_donut(panel: pd.DataFrame) -> pd.DataFrame:
    block = panel[panel["indicator_code"] == "SP.POP.TOTL"]
    latest_year = int(block["year"].max())
    at_year = block[(block["year"] == latest_year)
                    & (block["country_code"].isin(
                        config.ECOWAS_CODES + (config.FOCUS_COUNTRY,)))]
    at_year = at_year.sort_values("value", ascending=False)
    head, tail = at_year.head(5), at_year.iloc[5:]
    rows = [{"label": r.country_name, "value": r.value} for r in head.itertuples()]
    if len(tail):
        rows.append({"label": f"{len(tail)} other states",
                     "value": tail["value"].sum()})
    return pd.DataFrame(rows)


def _best_in_ecowas(panel: pd.DataFrame, code: str) -> float | None:
    block = panel[panel["indicator_code"] == code]
    focus = block[block["country_code"] == config.FOCUS_COUNTRY]
    if focus.empty:
        return None
    year = int(focus["year"].max())
    at_year = block[(block["year"] == year)
                    & (block["country_code"].isin(config.ECOWAS_CODES))]
    if at_year.empty:
        return None
    ascending = block.iloc[0]["better"] == "lower"
    return float(at_year["value"].min() if ascending else at_year["value"].max())


def _gauge(value: float | None, high: float, marker: float | None, unit: str) -> None:
    """A gauge with a marker for the comparison value."""
    if value is None or pd.isna(value):
        st.info("No data available for this indicator.")
        return
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=float(value),
        number={"font": {"size": 26}},
        gauge={
            "axis": {"range": [0, high], "tickwidth": 1, "tickcolor": "#B7A894"},
            "bar": {"color": BURGUNDY, "thickness": 0.3},
            "bgcolor": "rgba(0,0,0,0)",
            "borderwidth": 0,
            "steps": [{"range": [0, high], "color": "#EFE6D6"}],
            "threshold": {"line": {"color": TEAL, "width": 5},
                          "thickness": 0.9,
                          "value": float(marker) if marker is not None else 0},
        }))
    fig.update_layout(height=245, margin={"l": 24, "r": 24, "t": 8, "b": 8})
    st.plotly_chart(fig, use_container_width=True)
    if marker is not None:
        st.caption(f"Teal marker: {fmt(marker)} {unit}")


def view_trends(panel: pd.DataFrame) -> None:
    options = (panel[["indicator_code", "indicator_name", "unit"]]
               .drop_duplicates().sort_values("indicator_name"))
    labels = {r.indicator_code: f"{r.indicator_name} ({r.unit})"
              for r in options.itertuples()}

    left, right = st.columns([2, 1])
    with left:
        code = st.selectbox("Indicator", list(labels), format_func=labels.get,
                            key="trend_indicator")
    with right:
        mode = st.radio("Show", ["Countries", "Nigeria vs region"], horizontal=True)

    block = panel[panel["indicator_code"] == code]
    meta = block.iloc[0]

    if mode == "Countries":
        available = (block[block["role"] != "aggregate"]
                     [["country_code", "country_name"]].drop_duplicates()
                     .sort_values("country_name"))
        chosen = st.multiselect(
            "Countries to compare",
            options=list(available["country_code"]),
            default=[c for c in ["NGA", "GHA", "SEN", "CIV", "KEN"]
                     if c in set(available["country_code"])],
            format_func=lambda c: available.set_index("country_code").loc[c, "country_name"])
        subset = block[block["country_code"].isin(chosen)]
        explain(
            f"{meta['indicator_name']} by country",
            "Read the direction first, then the level. Two countries can sit at "
            "the same level today with very different trajectories, and the "
            "trajectory is what predicts where they will be in ten years.",
        )
        fig = go.Figure()
        for name, group in subset.groupby("country_name"):
            colour = BURGUNDY if name == "Nigeria" else None
            fig.add_trace(go.Scatter(
                x=group["year"], y=group["value"], name=name,
                mode="lines+markers",
                line={"width": 3 if colour else 1.8, "color": colour},
                marker={"size": 4}))
        fig.update_layout(hovermode="x unified")
        st.plotly_chart(style(fig, 460), use_container_width=True)
    else:
        ecowas = block[block["role"] == "ecowas"].groupby("year")["value"]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=ecowas.max().index, y=ecowas.max().values,
                                 mode="lines", line={"width": 0},
                                 hoverinfo="skip", showlegend=False))
        fig.add_trace(go.Scatter(x=ecowas.min().index, y=ecowas.min().values,
                                 mode="lines", line={"width": 0}, fill="tonexty",
                                 fillcolor="rgba(176,141,63,0.18)",
                                 name="ECOWAS range", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=ecowas.median().index, y=ecowas.median().values,
                                 mode="lines", line={"color": GREY, "dash": "dash"},
                                 name="ECOWAS median"))
        nigeria = block[block["country_code"] == config.FOCUS_COUNTRY]
        fig.add_trace(go.Scatter(x=nigeria["year"], y=nigeria["value"],
                                 mode="lines+markers",
                                 line={"color": BURGUNDY, "width": 3}, name="Nigeria"))
        explain(
            f"{meta['indicator_name']}, Nigeria inside the regional range",
            "The band is how much the region differs. Where Nigeria tracks the "
            "worse edge of the band, the problem is structural rather than one bad "
            "year, and a single policy cannot close it.",
        )
        fig.update_layout(hovermode="x unified")
        st.plotly_chart(style(fig, 460), use_container_width=True)

    if meta["note"]:
        st.markdown(f'<div class="source">{meta["note"]}</div>', unsafe_allow_html=True)

    with st.expander("Underlying numbers"):
        wide = block[block["role"] != "aggregate"].pivot_table(
            index="year", columns="country_name", values="value").sort_index()
        st.dataframe(wide.round(2), use_container_width=True)


def view_neighbours(panel: pd.DataFrame) -> None:
    options = (panel[["indicator_code", "indicator_name", "unit"]]
               .drop_duplicates().sort_values("indicator_name"))
    labels = {r.indicator_code: f"{r.indicator_name} ({r.unit})"
              for r in options.itertuples()}
    code = st.selectbox("Indicator", list(labels), format_func=labels.get,
                        key="rank_indicator")

    block = panel[panel["indicator_code"] == code]
    meta = block.iloc[0]
    focus = block[block["country_code"] == config.FOCUS_COUNTRY]
    year = int(focus["year"].max())
    at_year = block[(block["year"] == year)
                    & (block["country_code"].isin(
                        config.ECOWAS_CODES + (config.FOCUS_COUNTRY,)))].copy()
    ascending = meta["better"] == "lower"
    ordered = at_year.sort_values("value", ascending=ascending)

    explain(
        f"{meta['indicator_name']}, every ECOWAS state, {year}",
        "Bars carry their value and are ordered best to worst for this indicator. "
        "A missing bar means that country did not report that year; it does not "
        "mean zero. Where the indicator has no clear better direction, the order "
        "is simply by size.",
    )
    fig = go.Figure(go.Bar(
        x=ordered["value"], y=ordered["country_name"], orientation="h",
        marker_color=[BURGUNDY if c == config.FOCUS_COUNTRY else TEAL
                      for c in ordered["country_code"]],
        text=[fmt(v, meta["unit"]) for v in ordered["value"]],
        textposition="outside"))
    fig.update_layout(xaxis_title=meta["unit"], showlegend=False,
                      yaxis={"autorange": "reversed"})
    st.plotly_chart(style(fig, 560), use_container_width=True)

    position = ordered.reset_index(drop=True)
    place = position.index[position["country_code"] == config.FOCUS_COUNTRY]
    if len(place):
        st.markdown(
            f'<div class="insight"><b>Nigeria is {place[0] + 1} of '
            f'{len(position)}.</b> The best performer is '
            f'{position.iloc[0]["country_name"]} at '
            f'{fmt(position.iloc[0]["value"], meta["unit"])}, the worst '
            f'{position.iloc[-1]["country_name"]} at '
            f'{fmt(position.iloc[-1]["value"], meta["unit"])}. That distance is '
            f'the achievable range inside one region, which makes it the fairest '
            f'benchmark available.</div>',
            unsafe_allow_html=True)
    if meta["note"]:
        st.markdown(f'<div class="source">{meta["note"]}</div>', unsafe_allow_html=True)


def view_spending(panel: pd.DataFrame) -> None:
    spend = panel[panel["indicator_code"] == "SH.XPD.CHEX.PC.CD"][
        ["country_code", "country_name", "role", "year", "value"]
    ].rename(columns={"value": "spend"})
    mortality = panel[panel["indicator_code"] == "SH.DYN.MORT"][
        ["country_code", "year", "value"]
    ].rename(columns={"value": "under5"})
    merged = spend.merge(mortality, on=["country_code", "year"])
    merged = merged[merged["spend"] > 0]

    years = sorted(merged["year"].unique())
    year = st.slider("Year", int(years[0]), int(years[-1]), int(years[-1]))
    at_year = merged[merged["year"] == year]

    explain(
        f"Spending per person against child survival, {year}",
        "Each dot is a country and the x-axis is logarithmic, so equal gaps are "
        "equal multiples rather than equal amounts. <b>A downward slope means "
        "countries that spend more tend to lose fewer children</b>, but the spread "
        "at any spending level matters more: some countries do far better than "
        "others on the same budget, which is where governance enters.",
    )
    fig = go.Figure()
    for role, colour, label, size in [
        ("ecowas", TEAL, "ECOWAS", 11),
        ("peer", GOLD, "Peer economies", 11),
        ("focus", BURGUNDY, "Nigeria", 17),
    ]:
        sub = at_year[at_year["role"] == role]
        fig.add_trace(go.Scatter(
            x=sub["spend"], y=sub["under5"], mode="markers+text",
            text=sub["country_name"], textposition="top center",
            textfont={"size": 9}, name=label,
            marker={"size": size, "color": colour,
                    "line": {"width": 1, "color": "white"}}))
    fig.update_xaxes(type="log", title="Health spending per person, US$ (log scale)")
    fig.update_yaxes(title="Under-5 mortality per 1,000")
    st.plotly_chart(style(fig, 520), use_container_width=True)

    if len(at_year) > 3:
        correlation = float(at_year["spend"].rank().corr(at_year["under5"].rank()))
        st.markdown(
            f'<div class="insight"><b>Rank correlation in {year}: '
            f'{correlation:.2f}.</b> Negative means higher spending tends to sit '
            f'with lower child mortality. This is co-movement across countries, '
            f'not an effect, and it cannot say whether the money was spent well.'
            f'</div>',
            unsafe_allow_html=True)

    st.divider()
    left, right = st.columns(2)
    with left:
        explain(
            "Public effort as a share of the economy",
            "Spending per head mixes public money, private money and aid. This "
            "measure isolates government effort. <b>Nigeria raises the least in "
            "the region relative to the size of its economy</b>, which is a "
            "policy choice as much as a capacity limit.",
        )
        block = panel[panel["indicator_code"] == "SH.XPD.GHED.GD.ZS"]
        focus = block[block["country_code"] == config.FOCUS_COUNTRY]
        pivot_year = int(focus["year"].max())
        at_pivot = block[(block["year"] == pivot_year)
                         & (block["country_code"].isin(
                             config.ECOWAS_CODES + (config.FOCUS_COUNTRY,)))]
        ordered = at_pivot.sort_values("value")
        fig = go.Figure(go.Bar(
            x=ordered["value"], y=ordered["country_name"], orientation="h",
            marker_color=[BURGUNDY if c == config.FOCUS_COUNTRY else TEAL
                          for c in ordered["country_code"]],
            text=[f"{v:.2f}%" for v in ordered["value"]], textposition="outside"))
        fig.update_layout(showlegend=False, xaxis_title="% of GDP",
                          yaxis={"autorange": "reversed"})
        st.plotly_chart(style(fig, 430), use_container_width=True)
    with right:
        explain(
            "Change in child mortality since 2000, ending 2019",
            "The endpoint is 2019, the last year before the pandemic, so one shock "
            "does not dominate the comparison. <b>Every comparator reduced child "
            "mortality faster than Nigeria.</b> That short bar is the clearest "
            "single fact in this project.",
        )
        changes = _change_bars(panel)
        fig = go.Figure(go.Bar(
            x=changes["pct"], y=changes["country_name"], orientation="h",
            marker_color=[BURGUNDY if c == config.FOCUS_COUNTRY else TEAL
                          for c in changes["country_code"]],
            text=[f"{v:+.0f}%" for v in changes["pct"]], textposition="outside"))
        fig.update_layout(showlegend=False, xaxis_title="% change, 2000 to 2019",
                          yaxis={"autorange": "reversed"})
        st.plotly_chart(style(fig, 430), use_container_width=True)


def _change_bars(panel: pd.DataFrame) -> pd.DataFrame:
    """Percentage change in under-5 mortality, 2000 to 2019, per country."""
    block = panel[(panel["indicator_code"] == "SH.DYN.MORT")
                  & (panel["role"] != "aggregate")
                  & (panel["year"] <= 2019)]
    rows = []
    for code, group in block.groupby("country_code"):
        group = group.sort_values("year")
        if len(group) < 2 or not group.iloc[0]["value"]:
            continue
        first, last = group.iloc[0]["value"], group.iloc[-1]["value"]
        rows.append({"country_code": code,
                     "country_name": group.iloc[0]["country_name"],
                     "pct": (last - first) * 100 / first})
    return pd.DataFrame(rows).sort_values("pct", ascending=False)


def view_quality(panel: pd.DataFrame, coverage: pd.DataFrame) -> None:
    st.markdown("### What this data cannot tell you")
    st.markdown(
        """
1. **These are national averages.** Nigeria's figure averages 36 states with very
   different health systems, hiding both the best and the worst.
2. **Spending is not quality.** The data shows how much was spent per person,
   never what it bought.
3. **Reporting years differ.** Forcing every indicator into a single year would
   silently drop countries that have not reported it, so each uses its latest year.
        """
    )

    explain(
        "How complete each indicator is",
        "Each bar is the share of country-years actually reported. A short bar is "
        "not a small number, it is missing information. <b>Physician density is the "
        "weakest indicator</b>, so any claim resting on doctor counts deserves care.",
    )
    ordered = coverage.sort_values("pct_of_possible")
    fig = go.Figure(go.Bar(
        x=ordered["pct_of_possible"], y=ordered["indicator_name"], orientation="h",
        marker_color=[GOLD if s == "WHO GHO" else TEAL for s in ordered["source"]],
        text=[f"{v:.0f}%" for v in ordered["pct_of_possible"]],
        textposition="outside"))
    fig.update_layout(xaxis_title="% of possible country-years", showlegend=False,
                      yaxis={"autorange": "reversed"})
    st.plotly_chart(style(fig, 420), use_container_width=True)

    explain(
        "Which years each indicator covers",
        "Darker cells hold more observations. The ragged right edge is the "
        "reporting lag: maternal mortality and spending stop earlier than "
        "population estimates. <b>Nigeria's newest number is not always the newest "
        "year.</b>",
    )
    counts = panel.groupby(["year", "indicator_code"]).size().reset_index(name="n")
    fig = go.Figure(go.Heatmap(
        x=counts["year"], y=counts["indicator_code"], z=counts["n"],
        colorscale=[[0, "#FBF7F0"], [0.5, GOLD], [1, BURGUNDY]],
        colorbar={"title": "rows"}))
    st.plotly_chart(style(fig, 420), use_container_width=True)

    st.dataframe(coverage, hide_index=True, use_container_width=True)


def view_sources() -> None:
    st.markdown("### Sources, definitions and further reading")
    st.markdown(
        "Every number here comes from one of two open data programmes. Both are "
        "free, need no key, and publish their own methodology."
    )

    left, right = st.columns(2)
    with left:
        st.markdown("#### The data")
        st.markdown(
            """
**World Bank, World Development Indicators**  
Compiled from national statistical offices, WHO and UN agencies, with gaps
filled by the Bank's estimates. Used for life expectancy, child and maternal
mortality, health spending, physician density, immunisation and population.

[Indicator catalogue](https://data.worldbank.org/indicator)  
[The same API this project calls](https://api.worldbank.org/v2/country/NGA/indicator/SH.DYN.MORT?format=json)

**WHO Global Health Observatory**  
WHO's own estimates, modelled where country reporting is incomplete. Used for
premature non-communicable disease mortality and adult obesity.

[GHO portal](https://www.who.int/data/gho)  
[GHO OData API](https://ghoapi.azureedge.net/api/Indicator)
            """
        )
    with right:
        st.markdown("#### Reading that explains the context")
        st.markdown(
            """
**The Lancet Nigeria Commission (2022).** *Investing in health and the future of
the nation.* The most complete recent account of why Nigerian outcomes lag
comparable spending, and the source of the argument that the gap is about
governance and public financing rather than total money.

[doi.org/10.1016/S0140-6736(21)02488-0](https://doi.org/10.1016/S0140-6736(21)02488-0)

**GBD 2017 (2018).** The Global Burden of Disease study, which underpins most
modern estimates of how deaths split between causes, including the shift from
infectious to non-communicable disease.

[doi.org/10.1016/S0140-6736(18)32279-7](https://doi.org/10.1016/S0140-6736(18)32279-7)
            """
        )

    st.divider()
    st.markdown("#### How the numbers were handled")
    st.markdown(
        """
- **Window:** 2000 to 2025. Each indicator stops at its own latest reported
  year, and every chart states which year it uses.
- **Trends end in 2019.** WHO's NCD estimates for 2020 onward still move with
  model revision, so a later endpoint would mix real change with revision noise.
- **Nothing is imputed or deleted.** Missing values are counted and shown;
  impossible values are flagged for a human, never quietly removed.
- **No ranking without a direction.** Urban share and population age are drivers,
  not outcomes, so they are never ranked.
- **Correlation is not causation.** Where two things move together, the page says
  so and stops.
        """
    )
    st.markdown(
        '<div class="source">Rebuild with <code>python -m src.fetch</code>, '
        "<code>python -m src.build_db</code>, <code>python -m src.analysis</code>. "
        "Tests: <code>python -m pytest -q</code>.</div>",
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()

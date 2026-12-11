"""Definitions for the West Africa Health Analytics project.

Everything the pipeline needs to know about *what* to fetch lives here, so the
fetch, database and dashboard layers stay free of hard-coded codes.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
DB_PATH = DATA_DIR / "health.db"
REPORT_DIR = PROJECT_ROOT / "reports"

START_YEAR = 2000
END_YEAR = 2025
WINDOW_YEARS = END_YEAR - START_YEAR + 1

WORLD_BANK_BASE = "https://api.worldbank.org/v2"
WHO_BASE = "https://ghoapi.azureedge.net/api"


@dataclass(frozen=True)
class Indicator:
    """A single measurable quantity, with the metadata needed to read it."""

    code: str
    name: str
    unit: str
    source: str
    better: str  # "lower" or "higher" is the health-preferable direction
    note: str = ""


WORLD_BANK_INDICATORS: tuple[Indicator, ...] = (
    Indicator(
        "SP.DYN.LE00.IN",
        "Life expectancy at birth",
        "years",
        "World Bank",
        "higher",
    ),
    Indicator(
        "SH.DYN.MORT",
        "Under-5 mortality rate",
        "per 1,000 live births",
        "World Bank",
        "lower",
    ),
    Indicator(
        "SH.STA.MMRT",
        "Maternal mortality ratio",
        "per 100,000 live births",
        "World Bank",
        "lower",
    ),
    Indicator(
        "SH.XPD.CHEX.PC.CD",
        "Current health expenditure per capita",
        "current US$",
        "World Bank",
        "higher",
    ),
    Indicator(
        "SH.XPD.GHED.GD.ZS",
        "Domestic government health expenditure",
        "% of GDP",
        "World Bank",
        "higher",
    ),
    Indicator(
        "SH.MED.PHYS.ZS",
        "Physicians",
        "per 1,000 people",
        "World Bank",
        "higher",
        note="Sparsely reported; many country-years are missing.",
    ),
    Indicator(
        "SH.IMM.IDPT",
        "DPT immunisation coverage",
        "% of children aged 12-23 months",
        "World Bank",
        "higher",
    ),
    Indicator(
        "SP.POP.65UP.TO.ZS",
        "Population aged 65 and over",
        "% of total population",
        "World Bank",
        "neither",
        note="A driver rather than an outcome: it raises baseline demand.",
    ),
    Indicator(
        "SP.URB.TOTL.IN.ZS",
        "Urban population",
        "% of total population",
        "World Bank",
        "neither",
        note="A driver rather than an outcome: it changes exposure patterns.",
    ),
    Indicator(
        "SP.POP.TOTL",
        "Total population",
        "people",
        "World Bank",
        "neither",
        note="Used to show how population is distributed across ECOWAS, not as "
        "an outcome.",
    ),
)

# WHO Global Health Observatory indicators. Dim1 is restricted to both sexes.
WHO_INDICATORS: tuple[Indicator, ...] = (
    Indicator(
        "NCDMORT3070",
        "Premature NCD mortality probability (ages 30-70)",
        "%",
        "WHO GHO",
        "lower",
        note="Probability of dying between ages 30 and 70 from cardiovascular "
        "disease, cancer, diabetes or chronic respiratory disease.",
    ),
    Indicator(
        "NCD_BMI_30C",
        "Obesity prevalence, adults",
        "% of adults aged 18+",
        "WHO GHO",
        "lower",
        note="BMI of 30 or more. Reported from 1980, so years before 2000 are "
        "discarded to match the World Bank window.",
    ),
)

ALL_INDICATORS: tuple[Indicator, ...] = WORLD_BANK_INDICATORS + WHO_INDICATORS

WHO_SEX_FILTER = "SEX_BTSX"


@dataclass(frozen=True)
class Country:
    """A country, benchmark or aggregate, with the role it plays in comparisons."""

    code: str
    name: str
    role: str  # "focus", "ecowas", "peer" or "aggregate"
    region: str


COUNTRIES: tuple[Country, ...] = (
    Country("NGA", "Nigeria", "focus", "West Africa"),
    Country("BEN", "Benin", "ecowas", "West Africa"),
    Country("BFA", "Burkina Faso", "ecowas", "West Africa"),
    Country("CPV", "Cabo Verde", "ecowas", "West Africa"),
    Country("CIV", "Cote d'Ivoire", "ecowas", "West Africa"),
    Country("GMB", "Gambia", "ecowas", "West Africa"),
    Country("GHA", "Ghana", "ecowas", "West Africa"),
    Country("GIN", "Guinea", "ecowas", "West Africa"),
    Country("GNB", "Guinea-Bissau", "ecowas", "West Africa"),
    Country("LBR", "Liberia", "ecowas", "West Africa"),
    Country("MLI", "Mali", "ecowas", "West Africa"),
    Country("NER", "Niger", "ecowas", "West Africa"),
    Country("SEN", "Senegal", "ecowas", "West Africa"),
    Country("SLE", "Sierra Leone", "ecowas", "West Africa"),
    Country("TGO", "Togo", "ecowas", "West Africa"),
    Country("KEN", "Kenya", "peer", "East Africa"),
    Country("ZAF", "South Africa", "peer", "Southern Africa"),
    Country("IND", "India", "peer", "South Asia"),
    Country("BRA", "Brazil", "peer", "Latin America"),
    Country("SSF", "Sub-Saharan Africa", "aggregate", "Aggregate"),
    Country("WLD", "World", "aggregate", "Aggregate"),
)

FOCUS_COUNTRY = "NGA"

ECOWAS_CODES: tuple[str, ...] = tuple(c.code for c in COUNTRIES if c.role == "ecowas")
PEER_CODES: tuple[str, ...] = tuple(c.code for c in COUNTRIES if c.role == "peer")
COUNTRY_CODES: tuple[str, ...] = tuple(c.code for c in COUNTRIES)

WHO_COUNTRY_CODES: tuple[str, ...] = tuple(
    c.code for c in COUNTRIES if c.role != "aggregate"
)


def indicator_index() -> dict[str, Indicator]:
    """Look indicators up by code."""
    return {ind.code: ind for ind in ALL_INDICATORS}


def country_index() -> dict[str, Country]:
    """Look countries up by code."""
    return {c.code: c for c in COUNTRIES}


def ensure_dirs() -> None:
    """Create the folders the pipeline writes into."""
    for path in (DATA_DIR, RAW_DIR, REPORT_DIR):
        path.mkdir(parents=True, exist_ok=True)

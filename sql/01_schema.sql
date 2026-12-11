-- Schema for the West Africa Health Analytics database.
-- Loaded by src/build_db.py. Sizes are deliberately small: the whole dataset is
-- a few thousand rows, so SQLite is plenty and keeps the project portable.

DROP TABLE IF EXISTS observations;
DROP TABLE IF EXISTS indicators;
DROP TABLE IF EXISTS countries;
DROP TABLE IF EXISTS data_quality;

CREATE TABLE countries (
    country_code TEXT PRIMARY KEY,
    country_name TEXT NOT NULL,
    role         TEXT NOT NULL CHECK (role IN ('focus', 'ecowas', 'peer', 'aggregate')),
    region       TEXT NOT NULL
);

CREATE TABLE indicators (
    indicator_code TEXT PRIMARY KEY,
    indicator_name TEXT NOT NULL,
    unit           TEXT NOT NULL,
    source         TEXT NOT NULL,
    better         TEXT NOT NULL CHECK (better IN ('lower', 'higher', 'neither')),
    note           TEXT NOT NULL DEFAULT ''
);

CREATE TABLE observations (
    country_code   TEXT NOT NULL REFERENCES countries(country_code),
    indicator_code TEXT NOT NULL REFERENCES indicators(indicator_code),
    year           INTEGER NOT NULL,
    value          REAL NOT NULL,
    source         TEXT NOT NULL,
    fetched_at     TEXT NOT NULL,
    PRIMARY KEY (country_code, indicator_code, year)
);

CREATE TABLE data_quality (
    issue_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    country_code   TEXT,
    indicator_code TEXT,
    issue          TEXT NOT NULL,
    detail         TEXT NOT NULL
);

CREATE INDEX idx_obs_indicator_year ON observations (indicator_code, year);
CREATE INDEX idx_obs_country ON observations (country_code);

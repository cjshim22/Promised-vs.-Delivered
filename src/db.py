"""SQLite storage.

Why SQLite: it is a single file, needs no server, and speaks SQL, so the analysis can be shown
as real queries and the tables export cleanly to CSV for Power BI.
`CREATE TABLE IF NOT EXISTS` makes setup safe to run any number of times.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS companies (
    ticker TEXT PRIMARY KEY,
    sector TEXT NOT NULL,
    cik INTEGER,
    name TEXT,
    segment TEXT,
    pilot INTEGER NOT NULL DEFAULT 0,
    peers TEXT                      -- comma-separated tickers
);

-- Every Item 2.02 8-K found, including ones we decide not to use (with the reason).
CREATE TABLE IF NOT EXISTS filings (
    accession TEXT PRIMARY KEY,
    ticker TEXT NOT NULL REFERENCES companies(ticker),
    form TEXT,
    filing_date TEXT,
    report_date TEXT,
    acceptance_raw TEXT,            -- as given in the submissions JSON
    acceptance_et TEXT,             -- ISO timestamp, America/New_York
    acceptance_index_et TEXT,       -- "Accepted" from the filing index page (cross-check)
    items TEXT,
    index_url TEXT,
    selected INTEGER NOT NULL DEFAULT 0,
    skip_reason TEXT
);

-- One row per earnings press release we analyze.
CREATE TABLE IF NOT EXISTS releases (
    release_id TEXT PRIMARY KEY,    -- ticker + accession
    accession TEXT NOT NULL REFERENCES filings(accession),
    ticker TEXT NOT NULL,
    filing_date TEXT,
    acceptance_et TEXT,
    exhibit_type TEXT,
    exhibit_description TEXT,
    exhibit_url TEXT,
    other_exhibits TEXT,            -- JSON list of other EX-99 urls (e.g. CFO commentary)
    text TEXT,
    text_chars INTEGER,
    status TEXT NOT NULL DEFAULT 'fetched',   -- fetched | exhibit_not_found | extract_failed ...
    session TEXT,                   -- bmo | amc | during_market | non_trading_day | unclear
    timing_flag TEXT,
    day0 TEXT,
    prior_close_date TEXT,
    first_open_date TEXT
);

CREATE TABLE IF NOT EXISTS extractions (
    release_id TEXT NOT NULL REFERENCES releases(release_id),
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    run_id INTEGER REFERENCES runs(run_id),
    status TEXT NOT NULL,           -- ok | extract_failed
    json TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    cost_usd REAL,
    created_at TEXT,
    PRIMARY KEY (release_id, model, prompt_version)
);

CREATE TABLE IF NOT EXISTS actuals (
    release_id TEXT NOT NULL REFERENCES releases(release_id),
    metric TEXT NOT NULL,           -- revenue | gross_margin | eps
    value REAL,
    basis TEXT,                     -- gaap | non_gaap | unclear
    fiscal_period TEXT,
    PRIMARY KEY (release_id, metric, basis)
);

CREATE TABLE IF NOT EXISTS guidance_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    release_id TEXT NOT NULL REFERENCES releases(release_id),
    metric TEXT,
    period TEXT,
    low REAL,
    high REAL,
    unit TEXT,
    basis TEXT
);

CREATE TABLE IF NOT EXISTS credibility (
    item_id INTEGER NOT NULL REFERENCES guidance_items(item_id),
    actual_release_id TEXT REFERENCES releases(release_id),
    actual_value REAL,
    outcome TEXT,                   -- beat | met | missed | not_comparable | pending
    note TEXT,
    PRIMARY KEY (item_id)
);

-- Long format: one row per release x horizon x measure x benchmark.
CREATE TABLE IF NOT EXISTS reactions (
    release_id TEXT NOT NULL REFERENCES releases(release_id),
    measure TEXT NOT NULL,          -- total | tradeable
    benchmark TEXT NOT NULL,        -- raw | SMH | SPY
    horizon INTEGER NOT NULL,       -- trading days after day 0
    value REAL,                     -- simple return (raw) or excess return (vs benchmark)
    PRIMARY KEY (release_id, measure, benchmark, horizon)
);

CREATE TABLE IF NOT EXISTS release_volume (
    release_id TEXT PRIMARY KEY REFERENCES releases(release_id),
    day0_volume REAL,
    avg_prior_volume REAL,
    volume_ratio REAL
);

CREATE TABLE IF NOT EXISTS handcheck (
    release_id TEXT NOT NULL,
    field TEXT NOT NULL,
    claude_value TEXT,
    human_value TEXT,
    agree INTEGER,
    PRIMARY KEY (release_id, field)
);

-- Leadership-change module (exploratory, case studies). One row per 8-K with Item 5.02.
CREATE TABLE IF NOT EXISTS leadership_filings (
    accession TEXT PRIMARY KEY,
    ticker TEXT NOT NULL REFERENCES companies(ticker),
    filing_date TEXT,
    acceptance_et TEXT,
    items TEXT,                     -- all 8-K items in the filing, e.g. "2.02,5.02,9.01"
    index_url TEXT,
    text TEXT,                      -- Item 5.02 section + any non-earnings EX-99 announcement
    officer_mention INTEGER,        -- 1 if it names a top-officer title (sent to Claude)
    status TEXT,                    -- fetched | fetch_failed | classified | classify_failed | skipped_no_officer
    json TEXT,                      -- Claude's classification
    model TEXT,
    prompt_version TEXT,
    cost_usd REAL
);

-- One row per person per change, from Claude's classification.
CREATE TABLE IF NOT EXISTS leadership_changes (
    accession TEXT NOT NULL REFERENCES leadership_filings(accession),
    seq INTEGER NOT NULL,
    ticker TEXT NOT NULL,
    person TEXT,
    roles TEXT,                     -- comma list: ceo,cfo,coo,president
    tier TEXT,                      -- primary (CEO or CFO) | secondary (COO / president only)
    change TEXT,                    -- departure | appointment | role_change
    interim TEXT,                   -- interim | permanent | unclear
    origin TEXT,                    -- internal | external | unclear | not_applicable
    timing TEXT,                    -- sudden | planned | unclear
    effective_date TEXT,
    reason_stated TEXT,
    evidence TEXT,
    PRIMARY KEY (accession, seq)
);

CREATE TABLE IF NOT EXISTS runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT,
    finished_at TEXT,
    phase TEXT,
    description TEXT,
    n_items INTEGER,
    n_ok INTEGER,
    n_failed INTEGER,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    cost_usd REAL DEFAULT 0,
    status TEXT
);
"""


def connect(path: Path | str = config.DB_PATH) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('schema_version', ?)",
        (str(config.SCHEMA_VERSION),),
    )
    conn.commit()


def schema_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    return int(row["value"]) if row else 0

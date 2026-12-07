"""All tunable values for Said vs. Delivered.

Values marked `# APPROVED 2026-11-30` were proposed in Phase 0 and approved by Chris on 2026-11-30.
Changing an approved value needs his OK and a CHANGELOG entry.

Why one config file: the pipeline is sector-agnostic, so adding a sector later means adding
an entry to SECTORS below and re-running, with no code changes.
"""

from pathlib import Path

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "svd.db"
SEC_CACHE_DIR = DATA_DIR / "cache" / "sec"
REVIEW_DIR = DATA_DIR / "review"
EXPORT_DIR = DATA_DIR / "exports"
PROMPTS_DIR = ROOT / "prompts"

SCHEMA_VERSION = 1

# ---------------------------------------------------------------------------
# Sector universe
# ---------------------------------------------------------------------------
ACTIVE_SECTOR = "semiconductors"

# APPROVED 2026-11-30 (company list, pilot flags, peers). QRVO replaced by DIOD the same day, see CHANGELOG.
# Selection rules: US-listed, files 8-K/10-Q/10-K with the SEC (so foreign filers that use
# 6-K, like TSM and ASML, are excluded), and gives numeric next-quarter guidance in its
# earnings release. Mix of designers, manufacturers and equipment makers, large to mid cap.
# Segment labels: "design" (fabless), "idm" (designs + owns fabs), "equipment" (tools,
# materials, packaging/test).
SECTORS = {
    "semiconductors": {
        "benchmark_etf": "SMH",       # main benchmark: excess return = stock - SMH
        "secondary_benchmark": "SPY",  # secondary: excess return = stock - SPY
        "companies": {
            # ticker: segment, pilot?, peers (3-4, all inside the universe so peer data exists)
            # --- Designers (fabless) ---
            "NVDA": {"segment": "design", "pilot": True,  "peers": ["AMD", "AVGO", "MRVL", "INTC"]},
            "AMD":  {"segment": "design", "pilot": True,  "peers": ["NVDA", "INTC", "QCOM"]},
            "AVGO": {"segment": "design", "pilot": False, "peers": ["MRVL", "NVDA", "QCOM"]},
            "QCOM": {"segment": "design", "pilot": False, "peers": ["AVGO", "SWKS", "ADI"]},
            "MRVL": {"segment": "design", "pilot": False, "peers": ["AVGO", "NVDA", "RMBS"]},
            "MPWR": {"segment": "design", "pilot": True,  "peers": ["ADI", "TXN", "ON", "MCHP"]},
            "LSCC": {"segment": "design", "pilot": False, "peers": ["MCHP", "SLAB", "AMD"]},
            "RMBS": {"segment": "design", "pilot": False, "peers": ["MRVL", "MU", "LSCC"]},
            "CRUS": {"segment": "design", "pilot": False, "peers": ["SWKS", "SLAB", "QCOM"]},
            "SLAB": {"segment": "design", "pilot": False, "peers": ["NXPI", "MCHP", "LSCC"]},
            # --- Manufacturers (IDMs: design and own fabs) ---
            "INTC": {"segment": "idm", "pilot": True,  "peers": ["AMD", "NVDA", "TXN"]},
            "TXN":  {"segment": "idm", "pilot": True,  "peers": ["ADI", "MCHP", "NXPI", "ON"]},
            "ADI":  {"segment": "idm", "pilot": False, "peers": ["TXN", "MCHP", "NXPI", "MPWR"]},
            "MU":   {"segment": "idm", "pilot": True,  "peers": ["INTC", "RMBS", "AMKR"]},
            "MCHP": {"segment": "idm", "pilot": False, "peers": ["TXN", "ADI", "NXPI", "ON"]},
            "ON":   {"segment": "idm", "pilot": False, "peers": ["NXPI", "TXN", "MCHP", "MPWR"]},
            "NXPI": {"segment": "idm", "pilot": False, "peers": ["ON", "TXN", "MCHP", "ADI"]},
            "SWKS": {"segment": "idm", "pilot": False, "peers": ["QCOM", "CRUS", "DIOD"]},
            # DIOD replaces QRVO (Qorvo left the SEC ticker list after its merger with Skyworks).
            # Diodes is a US-listed IDM that gives numeric revenue and margin guidance.
            "DIOD": {"segment": "idm", "pilot": False, "peers": ["ON", "MCHP", "TXN"], "replacement_for": "QRVO"},
            # --- Equipment, materials, packaging & test ---
            "AMAT": {"segment": "equipment", "pilot": True,  "peers": ["LRCX", "KLAC", "TER"]},
            "LRCX": {"segment": "equipment", "pilot": True,  "peers": ["AMAT", "KLAC", "ENTG"]},
            "KLAC": {"segment": "equipment", "pilot": False, "peers": ["AMAT", "LRCX", "TER"]},
            "TER":  {"segment": "equipment", "pilot": False, "peers": ["KLAC", "AMKR", "AMAT"]},
            "ENTG": {"segment": "equipment", "pilot": False, "peers": ["LRCX", "AMAT", "KLAC"]},
            "AMKR": {"segment": "equipment", "pilot": False, "peers": ["TER", "MU", "INTC"]},
        },
    },
}

# Companies needing a known-event note (they stay in, but releases around the event get
# flagged as major one-offs by extraction and are excluded from default views).
KNOWN_EVENT_NOTES = {
    "SWKS": "Announced merger with Qorvo (Oct 2025); Qorvo no longer in the SEC ticker list by Nov 2026.",
    "INTC": "CEO change (Dec 2024 / Mar 2025) and US government equity stake (Aug 2025).",
}

# ---------------------------------------------------------------------------
# SEC EDGAR
# ---------------------------------------------------------------------------
SEC_MAX_REQUESTS_PER_SECOND = 4      # SEC allows 10/s; we stay well under it.
SEC_MAX_RETRIES = 5                  # on 429 / 5xx, with exponential backoff
SEC_BACKOFF_BASE_SECONDS = 2.0
SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
EARNINGS_8K_ITEM = "2.02"            # Item 2.02 = Results of Operations and Financial Condition
QUARTERS_TO_FETCH = 9                # 8 to analyze + 1 earlier so its guidance can be checked

# ---------------------------------------------------------------------------
# Timing (all times America/New_York)
# ---------------------------------------------------------------------------
MARKET_TZ = "America/New_York"
MARKET_CALENDAR = "XNYS"             # NYSE trading calendar (handles holidays, early closes)
MARKET_OPEN = "09:30"
MARKET_CLOSE = "16:00"

# ---------------------------------------------------------------------------
# Reactions
# ---------------------------------------------------------------------------
REACTION_HORIZONS = [0, 1, 5, 20]    # trading days after day 0
VOLUME_LOOKBACK_DAYS = 30            # day-0 volume / average of prior 30 trading days

# ---------------------------------------------------------------------------
# Credibility (guidance vs. later actuals)
# ---------------------------------------------------------------------------
# APPROVED 2026-11-30
# A "point" guide (e.g. "revenue of approximately $5.0B") has no range, so we treat it as a
# small band. Dollar and per-share items: +/-0.5% of the guided value. Margin items are already
# percentages, so a relative 0.5% would be too tight (0.4 points on a 75% margin); we use
# +/-0.25 percentage points instead.
POINT_GUIDE_TOLERANCE_REL = 0.005    # +/-0.5% for usd and usd_per_share
POINT_GUIDE_TOLERANCE_PP = 0.25      # +/-0.25 percentage points for percent metrics
# Basis must match (GAAP vs GAAP, non-GAAP vs non-GAAP), otherwise "not_comparable".
# APPROVED 2026-11-30 (METHODOLOGY section 2): next-quarter revenue guide midpoint vs. revenue
# just reported. Within +/-1% counts as "flat".
SEQ_GUIDE_FLAT_BAND = 0.01

# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
MIN_GROUP_N = 10                     # below this we show "not enough data"
BOOTSTRAP_ITERATIONS = 10_000
CONFIDENCE_LEVEL = 0.95
RANDOM_SEED = 42                     # so bootstrap CIs and samples are reproducible

# ---------------------------------------------------------------------------
# Claude extraction
# ---------------------------------------------------------------------------
# APPROVED 2026-11-30 (candidates). No model is locked until the Phase 3 comparison.
# Phase 3 runs the same 30 releases through a cheaper and a stronger tier and compares
# accuracy vs. cost; then we pick one.
MODEL_CANDIDATES = {
    "cheaper": "claude-haiku-5-5",
    "stronger": "claude-sonnet-5-5",
}
EXTRACTION_MODEL = "claude-sonnet-5-5" # LOCKED 2026-11-30 by Chris after the Phase 3 comparison
PROMPT_VERSION = "v1"
MAX_OUTPUT_TOKENS = 8000             # a ceiling, not a cost: billed tokens are what is used
EXTRACTION_EFFORT = "low"            # extraction is reading, not reasoning; low keeps thinking short
EXTRACT_RETRIES_ON_BAD_JSON = 1      # then mark the release extract_failed
BATCH_APPROVAL_THRESHOLD = 100       # any batch above this needs an explicit cost OK

# APPROVED 2026-11-30 (extraction categories)
THEMES = [
    "ai_datacenter",
    "tariffs_trade",
    "china_export_controls",
    "inventory",
    "pricing",
    "demand_strength",
    "demand_weakness",
    "cost_cuts",
    "buybacks_dividends",
    "supply_chain",
]
GUIDANCE_DIRECTIONS = ["raised", "maintained", "lowered", "initiated", "withdrawn", "not_given"]
TONES = ["confident", "neutral", "cautious"]

# ---------------------------------------------------------------------------
# Hand-check (accuracy)
# ---------------------------------------------------------------------------
HANDCHECK_SAMPLE_SIZE = 30

# ---------------------------------------------------------------------------
# Spending (Claude API)
# ---------------------------------------------------------------------------
# Chris's rule (2026-11-30): hard cap $10 for the whole project, aim for $5.
# Every paid run checks: money already spent (sum of runs.cost_usd) + this run's estimate
# must stay under BUDGET_CAP_USD, or the run refuses to start. A running run stops early
# if actual spend reaches the cap.
BUDGET_CAP_USD = 10.00
BUDGET_TARGET_USD = 5.00
# USD per million tokens (input, output), first-party API list prices, checked 2026-11-30.
PRICES_PER_MTOK = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
}
BATCH_DISCOUNT = 0.50                # Message Batches API bills 50% of list price
CHARS_PER_TOKEN_ESTIMATE = 3.0       # conservative (real releases run ~3.3-3.8 chars/token)
EST_OUTPUT_TOKENS_PER_RELEASE = 1500 # measured 2026-11-30: ~720-770 actual; doubled for safety

"""Phase 4a: said vs. delivered. Turns Claude's extractions into tables and scores each guide.

Steps (run:  python -m src.credibility):
1. Copy the locked model's extractions into `actuals` and `guidance_items` (one row per number).
2. For every next-quarter guide (revenue, gross margin, EPS), find the later release that reports
   that quarter and compare: beat (above the range), met (inside), missed (below).
3. Save the outcome in `credibility`, with a note whenever a guide can't be scored.

Design choices (each one sentence, for interviews):
- A guide is only compared with the release that reports the SAME fiscal quarter, checked by
  label, so a skipped or late filing can never pair the wrong quarters.
- GAAP is compared with GAAP and non-GAAP with non-GAAP; a guide whose basis is "unclear" is
  counted as not comparable instead of guessed. Revenue is the same on both bases, so it is one item.
- Point guides ("about 81%") get the approved tolerance band from config.py; ranges are used as given.
- Full-year guides are stored but not scored: a year mixes quarters already reported with ones
  still to come, so it is not a clean promise to check.
- No look-ahead: a guide is published in release R and judged only by a release AFTER R.
"""

from __future__ import annotations

import argparse
import json
import re

import config
from src import db

METRICS = ("revenue", "gross_margin", "eps")
_ACTUAL_METRIC = {"revenue": "revenue", "gross_margin": "gross_margin", "eps_diluted": "eps"}
_QLABEL = re.compile(r"^FY(\d{4}) Q([1-4])$")


def parse_q(label: str | None) -> tuple[int, int] | None:
    m = _QLABEL.match((label or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def next_q(label: str | None) -> str | None:
    q = parse_q(label)
    if not q:
        return None
    y, n = q
    return f"FY{y + 1} Q1" if n == 4 else f"FY{y} Q{n + 1}"


def target_quarter(item_period: str, release_period: str | None) -> str | None:
    """The fiscal quarter a guide is about, or None if it is not a single quarter."""
    p = (item_period or "").strip()
    if p.lower() == "next quarter":
        return next_q(release_period)
    return p if parse_q(p) else None


def outcome(actual: float, low: float, high: float, unit: str) -> str:
    if low > high:
        low, high = high, low
    if low == high:  # point guide: approved tolerance band
        tol = (config.POINT_GUIDE_TOLERANCE_PP if unit == "percent"
               else abs(low) * config.POINT_GUIDE_TOLERANCE_REL)
        low, high = low - tol, high + tol
    eps = 1e-9
    if actual > high + eps:
        return "beat"
    if actual < low - eps:
        return "missed"
    return "met"


def load_extractions(conn, model: str = None, prompt_version: str = config.PROMPT_VERSION) -> int:
    """Rebuild actuals + guidance_items from the locked model's extractions. Returns releases loaded."""
    model = model or config.EXTRACTION_MODEL
    if not model:
        raise SystemExit("EXTRACTION_MODEL is not set in config.py")
    rows = conn.execute("SELECT release_id, json FROM extractions WHERE model=? AND prompt_version=? "
                        "AND status='ok'", (model, prompt_version)).fetchall()
    conn.execute("DELETE FROM credibility")
    conn.execute("DELETE FROM guidance_items")
    conn.execute("DELETE FROM actuals")
    for r in rows:
        d = json.loads(r["json"])
        fp = d.get("fiscal_period")
        for a in d.get("actuals", []):
            m = _ACTUAL_METRIC.get(a["metric"])
            if m is None or a.get("value") is None:
                continue
            basis = "gaap" if m == "revenue" else a["basis"]
            conn.execute("INSERT OR IGNORE INTO actuals (release_id, metric, value, basis, fiscal_period) "
                         "VALUES (?,?,?,?,?)", (r["release_id"], m, a["value"], basis, fp))
        seen = set()
        for g in d.get("guidance_items", []):
            if g["metric"] not in METRICS or g.get("low") is None or g.get("high") is None:
                continue
            basis = "gaap" if g["metric"] == "revenue" else g["basis"]
            key = (g["metric"], g["period"], basis)
            if key in seen:  # revenue often listed once per basis: same number, keep one
                continue
            seen.add(key)
            conn.execute("INSERT INTO guidance_items (release_id, metric, period, low, high, unit, basis) "
                         "VALUES (?,?,?,?,?,?,?)",
                         (r["release_id"], g["metric"], g["period"], g["low"], g["high"], g["unit"], basis))
    conn.commit()
    return len(rows)


def score(conn) -> dict[str, int]:
    """Score every guidance item. Returns counts per outcome."""
    rel = {r["release_id"]: dict(r) for r in conn.execute(
        "SELECT r.release_id, r.ticker, r.acceptance_et, "
        "(SELECT fiscal_period FROM actuals a WHERE a.release_id = r.release_id LIMIT 1) AS fp "
        "FROM releases r")}
    by_ticker_q: dict[tuple[str, str], list[dict]] = {}
    for x in rel.values():
        if x["fp"]:
            by_ticker_q.setdefault((x["ticker"], x["fp"]), []).append(x)
    counts: dict[str, int] = {}
    conn.execute("DELETE FROM credibility")
    for g in conn.execute("SELECT * FROM guidance_items").fetchall():
        src = rel[g["release_id"]]
        tq = target_quarter(g["period"], src["fp"])
        actual_rid, value, note = None, None, ""
        if tq is None:
            res, note = "not_comparable", "not a single-quarter guide (e.g. full year)"
        elif g["basis"] not in ("gaap", "non_gaap"):
            res, note = "not_comparable", f"guide basis '{g['basis']}', can't match GAAP to GAAP"
        else:
            later = [x for x in by_ticker_q.get((src["ticker"], tq), [])
                     if x["acceptance_et"] > src["acceptance_et"]]
            if not later:
                res, note = "pending", f"no later release reports {tq} yet"
            else:
                actual_rid = min(later, key=lambda x: x["acceptance_et"])["release_id"]
                a = conn.execute("SELECT value FROM actuals WHERE release_id=? AND metric=? AND basis=?",
                                 (actual_rid, g["metric"], g["basis"])).fetchone()
                if a is None or a["value"] is None:
                    res, note = "not_comparable", f"{tq} release has no {g['basis']} {g['metric']}"
                else:
                    value = a["value"]
                    res = outcome(value, g["low"], g["high"], g["unit"])
        conn.execute("INSERT INTO credibility (item_id, actual_release_id, actual_value, outcome, note) "
                     "VALUES (?,?,?,?,?)", (g["item_id"], actual_rid, value, res, note))
        counts[res] = counts.get(res, 0) + 1
    conn.commit()
    return counts


ONE_OFF_REVIEW = config.REVIEW_DIR / "one_off_review.csv"


def load_one_off_review(path=None) -> dict[str, bool]:
    """release_id -> counts as a major one-off, from the reviewed list (empty if none yet)."""
    import csv

    path = path or ONE_OFF_REVIEW
    if not path.exists():
        return {}
    with open(path) as f:
        return {r["release_id"]: r["counts_as_major"].strip().lower() == "yes" for r in csv.DictReader(f)}


def release_table(conn, pilot_only: bool = True):
    """One row per release with what the primary questions need (pandas DataFrame).

    rev_outcome: how THIS release's revenue compared with the guide given one quarter earlier.
    seq_guide_dir: next-quarter revenue guide midpoint vs. revenue just reported (up/flat/down).
    """
    import pandas as pd

    q = ("SELECT r.release_id, r.ticker, r.acceptance_et, r.session, c.segment FROM releases r "
         "JOIN companies c USING(ticker)" + (" WHERE c.pilot=1" if pilot_only else ""))
    df = pd.DataFrame([dict(x) for x in conn.execute(q)])
    ext = {r["release_id"]: json.loads(r["json"]) for r in conn.execute(
        "SELECT release_id, json FROM extractions WHERE model=? AND prompt_version=? AND status='ok'",
        (config.EXTRACTION_MODEL, config.PROMPT_VERSION))}
    df["fiscal_period"] = df.release_id.map(lambda r: ext.get(r, {}).get("fiscal_period"))
    df["tone"] = df.release_id.map(lambda r: ext.get(r, {}).get("tone"))
    df["one_off_claude"] = df.release_id.map(lambda r: bool(ext.get(r, {}).get("major_one_off")))
    review = load_one_off_review()
    # The written rule (METHODOLOGY 4) decides; Claude's flag is only the candidate list. A flag
    # with no reviewed row counts as a one-off, so nothing slips through unreviewed.
    df["one_off"] = [review.get(r, flag) for r, flag in zip(df.release_id, df.one_off_claude)]

    rev_out = {r["actual_release_id"]: r["outcome"] for r in conn.execute(
        "SELECT c.actual_release_id, c.outcome FROM credibility c JOIN guidance_items g USING(item_id) "
        "WHERE g.metric='revenue' AND c.outcome IN ('beat','met','missed')")}
    df["rev_outcome"] = df.release_id.map(rev_out)

    rev = {r["release_id"]: r["value"] for r in conn.execute(
        "SELECT release_id, value FROM actuals WHERE metric='revenue'")}
    guide_mid = {}
    for g in conn.execute("SELECT g.release_id, g.period, g.low, g.high, a.fiscal_period FROM guidance_items g "
                          "JOIN (SELECT DISTINCT release_id, fiscal_period FROM actuals) a USING(release_id) "
                          "WHERE g.metric='revenue'"):
        if target_quarter(g["period"], g["fiscal_period"]) == next_q(g["fiscal_period"]):
            guide_mid.setdefault(g["release_id"], (g["low"] + g["high"]) / 2)

    def seq_dir(rid):
        if rid not in guide_mid or not rev.get(rid):
            return None
        ch = guide_mid[rid] / rev[rid] - 1
        band = config.SEQ_GUIDE_FLAT_BAND
        return "up" if ch > band else ("down" if ch < -band else "flat")

    df["seq_guide_dir"] = df.release_id.map(seq_dir)

    for bench in ("SMH", "SPY"):
        for meas in ("total", "tradeable"):
            for h in (1, 20):
                vals = {r["release_id"]: r["value"] for r in conn.execute(
                    "SELECT release_id, value FROM reactions WHERE measure=? AND benchmark=? AND horizon=?",
                    (meas, bench, h))}
                df[f"{meas}_d{h}_{bench}"] = df.release_id.map(vals)
    return df.sort_values(["ticker", "acceptance_et"]).reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.parse_args()
    conn = db.connect()
    n = load_extractions(conn)
    counts = score(conn)
    print(f"Loaded {n} extractions ({config.EXTRACTION_MODEL}, prompt {config.PROMPT_VERSION}).")
    print("Guidance items scored:", ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    for row in conn.execute(
            "SELECT g.metric, g.basis, c.outcome, COUNT(*) n FROM credibility c JOIN guidance_items g "
            "USING(item_id) WHERE c.outcome IN ('beat','met','missed') GROUP BY 1,2,3 ORDER BY 1,2,3"):
        print(f"  {row['metric']:<13}{row['basis']:<10}{row['outcome']:<8}{row['n']}")


if __name__ == "__main__":
    main()

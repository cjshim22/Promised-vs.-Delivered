"""Phase 4 tests: scoring guides against later actuals, and the clustered bootstrap. No network."""

import json

import numpy as np
import pandas as pd
import pytest

import config
from src import credibility, db, stats


def ext(fp, rev, guide=None, period="next quarter", gm=None, gm_guide=None, gm_basis="gaap", one_off=None):
    g = []
    if guide:
        g.append({"metric": "revenue", "period": period, "low": guide[0], "high": guide[1],
                  "unit": "usd_millions", "basis": "unclear", "as_stated": "x"})
        g.append({"metric": "revenue", "period": period, "low": guide[0], "high": guide[1],
                  "unit": "usd_millions", "basis": "non_gaap", "as_stated": "x"})  # duplicate, kept once
    if gm_guide:
        g.append({"metric": "gross_margin", "period": period, "low": gm_guide[0], "high": gm_guide[1],
                  "unit": "percent", "basis": gm_basis, "as_stated": "x"})
    a = [{"metric": "revenue", "value": rev, "unit": "usd_millions", "basis": "gaap"}]
    if gm is not None:
        a.append({"metric": "gross_margin", "value": gm, "unit": "percent", "basis": "gaap"})
    return {"fiscal_period": fp, "actuals": a, "guidance_items": g, "tone": "confident",
            "major_one_off": one_off}


@pytest.fixture
def conn(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EXTRACTION_MODEL", "m")
    c = db.connect(tmp_path / "t.db")
    c.execute("INSERT INTO companies (ticker, sector, pilot) VALUES ('X','semiconductors',1)")
    rels = [("X_1", "2025-01-10T16:05:00-05:00", ext("FY2025 Q1", 100, (105, 110), gm_guide=(50, 50))),
            ("X_2", "2025-04-10T16:05:00-04:00", ext("FY2025 Q2", 112, (110, 115), "FY2025 Q3", gm=50.2,
                                                     gm_guide=(51, 52), gm_basis="unclear")),
            ("X_3", "2025-07-10T16:05:00-04:00", ext("FY2025 Q3", 109, (100, 120), "FY2025")),
            ]
    for rid, acc, d in rels:
        c.execute("INSERT INTO filings (accession, ticker) VALUES (?, 'X')", (rid,))
        c.execute("INSERT INTO releases (release_id, accession, ticker, acceptance_et, session, text) "
                  "VALUES (?,?,'X',?,'amc','t')", (rid, rid, acc))
        c.execute("INSERT INTO extractions (release_id, model, prompt_version, status, json) "
                  "VALUES (?,'m',?,'ok',?)", (rid, config.PROMPT_VERSION, json.dumps(d)))
    c.commit()
    return c


def test_quarter_labels():
    assert credibility.next_q("FY2025 Q4") == "FY2026 Q1"
    assert credibility.next_q("FY2025 Q2") == "FY2025 Q3"
    assert credibility.target_quarter("next quarter", "FY2025 Q4") == "FY2026 Q1"
    assert credibility.target_quarter("FY2026", "FY2025 Q4") is None  # full year: not scored


def test_outcome_range_and_point_tolerance():
    assert credibility.outcome(111, 105, 110, "usd_millions") == "beat"
    assert credibility.outcome(105, 105, 110, "usd_millions") == "met"
    assert credibility.outcome(104.9, 105, 110, "usd_millions") == "missed"
    # point margin guide 50%: +/-0.25 pp band
    assert credibility.outcome(50.2, 50, 50, "percent") == "met"
    assert credibility.outcome(50.3, 50, 50, "percent") == "beat"
    # point dollar guide 1000: +/-0.5%
    assert credibility.outcome(1004, 1000, 1000, "usd_millions") == "met"
    assert credibility.outcome(994, 1000, 1000, "usd_millions") == "missed"


def test_scoring_matches_by_quarter_basis_and_never_looks_back(conn):
    credibility.load_extractions(conn)
    # revenue listed under two bases is stored once
    assert conn.execute("SELECT COUNT(*) FROM guidance_items WHERE release_id='X_1' AND metric='revenue'"
                        ).fetchone()[0] == 1
    credibility.score(conn)
    res = {(r["release_id"], r["metric"]): (r["outcome"], r["actual_release_id"]) for r in conn.execute(
        "SELECT g.release_id, g.metric, c.outcome, c.actual_release_id FROM credibility c "
        "JOIN guidance_items g USING(item_id)")}
    assert res[("X_1", "revenue")] == ("beat", "X_2")          # guided 105-110, got 112
    assert res[("X_1", "gross_margin")] == ("met", "X_2")       # 50.2 within 50 +/-0.25
    assert res[("X_2", "revenue")] == ("missed", "X_3")         # guided FY2025 Q3 110-115, got 109
    assert res[("X_2", "gross_margin")][0] == "not_comparable"  # basis unclear
    assert res[("X_3", "revenue")][0] == "not_comparable"       # full-year guide


def test_release_table_attaches_outcome_to_the_reporting_release(conn):
    credibility.load_extractions(conn)
    credibility.score(conn)
    df = credibility.release_table(conn).set_index("release_id")
    assert pd.isna(df.loc["X_1", "rev_outcome"])   # nothing guided before the first release
    assert df.loc["X_3", "rev_outcome"] == "missed"
    assert df.loc["X_1", "seq_guide_dir"] == "up"  # guide mid 107.5 vs 100 reported
    assert df.loc["X_2", "seq_guide_dir"] == "flat"  # guide mid 112.5 vs 112 reported (+0.4%)


def _fake(n_cos=6, per=5, shift=0.0, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(n_cos):
        for j in range(per):
            rows.append({"ticker": f"C{i}", "grp": "a" if j % 2 else "b",
                         "v": rng.normal(shift if j % 2 else 0, 0.01)})
    return pd.DataFrame(rows)


def test_cluster_bootstrap_is_reproducible_and_covers_mean():
    df = _fake()
    a = stats.cluster_ci(df, stats._mean("v"), iters=500)
    b = stats.cluster_ci(df, stats._mean("v"), iters=500)
    assert a == b
    est, lo, hi = a
    assert lo <= est <= hi


def test_cluster_bootstrap_detects_a_large_difference():
    df = _fake(shift=0.05)
    est, lo, hi = stats.cluster_ci(df, stats._diff("v", "grp", ["a"], ["b"]), iters=500)
    assert lo > 0 and est == pytest.approx(0.05, abs=0.01)


def test_small_groups_say_not_enough_data():
    df = _fake(n_cos=2, per=4)
    n, cell, _ = stats.group_cell(df, "v")
    assert n == 8 and cell == "not enough data"


def test_one_off_review_overrides_claude_flag(conn, tmp_path, monkeypatch):
    d = json.loads(conn.execute("SELECT json FROM extractions WHERE release_id='X_2'").fetchone()[0])
    d["major_one_off"] = "5-cent tax item"
    conn.execute("UPDATE extractions SET json=? WHERE release_id='X_2'", (json.dumps(d),))
    d["major_one_off"] = "CEO change"
    conn.execute("UPDATE extractions SET json=? WHERE release_id='X_3'", (json.dumps(d),))
    conn.commit()
    review = tmp_path / "one_off_review.csv"
    review.write_text("release_id,claude_flag,counts_as_major,reason,charge_pct_of_revenue\n"
                      "X_2,5-cent tax item,no,small,\n")
    monkeypatch.setattr(credibility, "ONE_OFF_REVIEW", review)
    credibility.load_extractions(conn)
    credibility.score(conn)
    df = credibility.release_table(conn).set_index("release_id")
    assert not df.loc["X_2", "one_off"]   # reviewed: does not count
    assert df.loc["X_3", "one_off"]       # flagged but not reviewed: still counts
    assert not df.loc["X_1", "one_off"]

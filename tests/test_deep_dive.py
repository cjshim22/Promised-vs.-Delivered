"""Phase 6 tests: leave-one-out deep dive, fast clustered bootstrap, export rules. No network."""

import numpy as np
import pandas as pd

import config
from src import deep_dive, export_for_bi, stats


def frame(n_co=6, per=4, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for c in range(n_co):
        for k in range(per):
            rows.append({"release_id": f"T{c}_{k}", "ticker": f"T{c}", "session": "amc", "one_off": False,
                         "rev_outcome": "beat" if (c + k) % 2 else "met",
                         "seq_guide_dir": "up" if k % 3 else "down",
                         "total_d1_SMH": rng.normal(0, .05), "tradeable_d1_SMH": rng.normal(0, .05),
                         "tradeable_d20_SMH": rng.normal(0, .08)})
    return pd.DataFrame(rows)


def test_fast_mean_matches_cluster_ci():
    d = frame()
    n, mu, lo, hi = deep_dive.fast_cluster_mean(d, "tradeable_d20_SMH", iters=300)
    est, lo2, hi2 = stats.cluster_ci(d, stats._mean("tradeable_d20_SMH"), iters=300)
    assert n == len(d) and np.isclose(mu, est) and np.isclose(lo, lo2) and np.isclose(hi, hi2)


def test_fast_diff_matches_cluster_ci():
    d = frame()
    mask = d.rev_outcome == "beat"
    _, _, diff, lo, hi = deep_dive.fast_cluster_diff(d, "tradeable_d1_SMH", mask, iters=300)
    est, lo2, hi2 = stats.cluster_ci(d, stats._diff("tradeable_d1_SMH", "rev_outcome", ["beat"], ["met"]), iters=300)
    assert np.isclose(diff, est) and np.isclose(lo, lo2) and np.isclose(hi, hi2)


def test_small_group_is_not_enough_data():
    d = frame(n_co=2, per=4)  # 8 releases < 10
    n, mu, lo, hi = deep_dive.fast_cluster_mean(d, "total_d1_SMH", iters=50)
    assert n == 8 and np.isnan(mu) and np.isnan(lo)


def test_leave_one_out_excludes_the_release():
    d = frame()
    ctx = deep_dive.loo_context(d, iters=200).set_index("release_id")
    for rid in ("T0_0", "T3_2"):
        others = d[d.release_id != rid]
        assert ctx.loc[rid, "all__tradeable_d20_SMH__n"] == len(others)
        assert np.isclose(ctx.loc[rid, "all__tradeable_d20_SMH__mean"], others.tradeable_d20_SMH.mean())
        r = d.set_index("release_id").loc[rid]
        same = others[others.rev_outcome == r.rev_outcome]
        assert ctx.loc[rid, "same_rev_outcome__total_d1_SMH__n"] == len(same)
        if len(same) >= config.MIN_GROUP_N:
            assert np.isclose(ctx.loc[rid, "same_rev_outcome__total_d1_SMH__mean"], same.total_d1_SMH.mean())


def test_one_offs_stay_out_of_the_pool_but_get_context():
    d = frame()
    d.loc[d.release_id == "T1_1", "one_off"] = True
    ctx = deep_dive.loo_context(d, iters=100).set_index("release_id")
    assert ctx.loc["T1_1", "all__total_d1_SMH__n"] == len(d) - 1      # pool excludes it, nothing else
    assert ctx.loc["T0_0", "all__total_d1_SMH__n"] == len(d) - 2      # one-off and itself left out


def test_scorecard_blanks_rates_below_ten():
    g = pd.DataFrame({"ticker": ["A"] * 8 + ["B"] * 10, "metric": "revenue", "basis": "gaap", "is_scored": True,
                      "outcome": ["beat"] * 8 + ["met"] * 5 + ["beat"] * 5})
    s = export_for_bi.scorecard(g).set_index("ticker")
    assert np.isnan(s.loc["A", "beat_rate"]) and "not enough data" in s.loc["A", "data_note"]
    assert s.loc["B", "beat_rate"] == 0.5 and s.loc["B", "n_scored"] == 10


def test_no_advice_words_in_export_text():
    text = " ".join(x[2] for x in export_for_bi.DICTIONARY) + export_for_bi.DISCLAIMER
    for w in ("buy", "sell", "price target", "outperform"):
        assert w not in text.lower().replace("buyback", "")


def test_track_record_and_report_on_a_small_db(tmp_path, monkeypatch):
    """Three releases of one company: the track record before X_3 holds only results known by then."""
    import json

    from src import credibility, db
    from tests.test_credibility import ext

    monkeypatch.setattr(config, "EXTRACTION_MODEL", "m")
    c = db.connect(tmp_path / "t.db")
    c.execute("INSERT INTO companies (ticker, sector, pilot) VALUES ('X','semiconductors',1)")
    rels = [("X_1", "2025-01-10T16:05:00-05:00", ext("FY2025 Q1", 100, (105, 110))),
            ("X_2", "2025-04-10T16:05:00-04:00", ext("FY2025 Q2", 112, (110, 115))),
            ("X_3", "2025-07-10T16:05:00-04:00", ext("FY2025 Q3", 120, (118, 122)))]
    for rid, acc, d in rels:
        c.execute("INSERT INTO filings (accession, ticker) VALUES (?, 'X')", (rid,))
        c.execute("INSERT INTO releases (release_id, accession, ticker, acceptance_et, session, text, exhibit_url) "
                  "VALUES (?,?,'X',?,'amc','t','https://example.org')", (rid, rid, acc))
        c.execute("INSERT INTO extractions (release_id, model, prompt_version, status, json) "
                  "VALUES (?,'m',?,'ok',?)", (rid, config.PROMPT_VERSION, json.dumps(d)))
    c.commit()
    credibility.load_extractions(c)
    credibility.score(c)
    df = credibility.release_table(c, pilot_only=False)
    tr = deep_dive.track_record_going_in(c, df).set_index("release_id")
    assert tr.loc["X_1", "prior_guides_scored"] == 0
    assert tr.loc["X_2", "prior_guides_scored"] == 0          # X_2's own result is not "going in"
    assert tr.loc["X_3", "prior_guides_scored"] == 1 and tr.loc["X_3", "prior_beat"] == 1
    text = deep_dive.report(c, "X", "2025-07-10", iters=20)
    assert "FY2025 Q3" in text and "**beat**" in text and "Research tool, not investment advice" in text


def test_p1_within_company_removes_a_pure_company_split():
    """If beat-heavy companies are simply lower on every release, the within-company gap is ~0."""
    rows = []
    for c in range(12):
        level = -0.05 if c < 6 else 0.05
        for k in range(6):
            beat = (k < 4) if c < 6 else (k < 2)
            rows.append({"release_id": f"C{c}_{k}", "ticker": f"C{c}", "session": "amc", "one_off": False,
                         "rev_outcome": "beat" if beat else "met", "tradeable_d20_SMH": level + 0.001 * k})
    out = stats.p1_within_company(pd.DataFrame(rows))
    assert out["companies"] == 12
    assert out["raw"][0] < -0.02                    # pooled: beat looks much lower
    assert abs(out["within"][0]) < 0.005            # within company: almost nothing left

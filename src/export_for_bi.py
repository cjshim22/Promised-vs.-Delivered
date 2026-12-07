"""Phase 6c: tidy CSV export for the Power BI dashboard.

Run:  python -m src.export_for_bi          (about 1 minute; no API calls, no downloads)
Writes data/exports/powerbi/*.csv plus data_dictionary.csv. Build steps: docs/POWER_BI_GUIDE.md.

Design choices (each one sentence, for interviews):
- A small star schema: one `companies` table, one row per release in `releases`, and detail
  tables (guidance, reactions, themes, leadership) that join on `ticker` or `release_id`, which
  is the shape Power BI handles best.
- Returns are stored as decimals (0.012 = +1.2%) so Power BI's percent format works directly.
- Anything that needs a 95% interval is computed here, in Python, because Power BI cannot do a
  company-clustered bootstrap; `group_summary` and `deepdive_context` carry n and the interval,
  and blank the average when n < 10 (with a "not enough data" label).
- Primary vs. exploratory is a column, so the dashboard can label exploratory results honestly.
"""

from __future__ import annotations

import csv
import json

import numpy as np
import pandas as pd

import config
from src import credibility, db, deep_dive

OUT = config.EXPORT_DIR / "powerbi"
DISCLAIMER = ("Research tool, not investment advice. Beat / met / missed is versus the company's own "
              "prior guidance; there are no Wall Street consensus estimates.")

SUMMARY_METRICS = {"total_d1_SMH": "Total day 1 vs SMH", "tradeable_d1_SMH": "Tradeable day 1 vs SMH",
                   "total_d20_SMH": "Total day 20 vs SMH", "tradeable_d20_SMH": "Tradeable day 20 vs SMH",
                   "tradeable_d20_SPY": "Tradeable day 20 vs SPY (check)"}
SUMMARY_DIMS = {"all": ("All releases", "primary"),
                "rev_outcome": ("Revenue vs. prior guide (P1)", "primary"),
                "seq_guide_dir": ("Next-quarter guide direction (P2)", "primary"),
                "tone": ("Tone", "exploratory"), "segment": ("Segment", "exploratory"),
                "session": ("Timing (before open / after close)", "exploratory")}


def _ext(conn) -> dict[str, dict]:
    return {r["release_id"]: json.loads(r["json"]) for r in conn.execute(
        "SELECT release_id, json FROM extractions WHERE model=? AND prompt_version=? AND status='ok'",
        (config.EXTRACTION_MODEL, config.PROMPT_VERSION))}


def companies(conn) -> pd.DataFrame:
    return pd.DataFrame([dict(r) for r in conn.execute(
        "SELECT ticker, name, segment, pilot, peers FROM companies ORDER BY ticker")])


def releases(conn, rt: pd.DataFrame, ext: dict) -> pd.DataFrame:
    meta = pd.DataFrame([dict(r) for r in conn.execute(
        "SELECT r.release_id, r.filing_date, r.timing_flag, r.day0, r.exhibit_url, v.volume_ratio "
        "FROM releases r LEFT JOIN release_volume v USING(release_id)")])
    df = rt.merge(meta, on="release_id", how="left")

    def actual(rid, metric, basis=None):
        for a in ext.get(rid, {}).get("actuals", []):
            if a["metric"] == metric and (basis is None or a["basis"] == basis):
                return a["value"]
        return None

    def next_guide(rid):
        d = ext.get(rid, {})
        for g in d.get("guidance_items", []):
            if g["metric"] == "revenue" and credibility.target_quarter(
                    g["period"], d.get("fiscal_period")) == credibility.next_q(d.get("fiscal_period")):
                return g["low"], g["high"]
        return None, None

    df["revenue_musd"] = df.release_id.map(lambda r: actual(r, "revenue"))
    df["gross_margin_gaap_pct"] = df.release_id.map(lambda r: actual(r, "gross_margin", "gaap"))
    df["eps_diluted_gaap"] = df.release_id.map(lambda r: actual(r, "eps_diluted", "gaap"))
    df["eps_diluted_non_gaap"] = df.release_id.map(lambda r: actual(r, "eps_diluted", "non_gaap"))
    g = df.release_id.map(next_guide)
    df["next_q_rev_guide_low_musd"] = [x[0] for x in g]
    df["next_q_rev_guide_high_musd"] = [x[1] for x in g]
    df["next_q_rev_guide_mid_musd"] = (df.next_q_rev_guide_low_musd + df.next_q_rev_guide_high_musd) / 2
    df["guidance_direction_claude"] = df.release_id.map(lambda r: ext.get(r, {}).get("guidance_direction"))
    df["tone_evidence"] = df.release_id.map(lambda r: ext.get(r, {}).get("tone_evidence"))
    df["one_off_description"] = df.release_id.map(lambda r: ext.get(r, {}).get("major_one_off"))
    df["gap_d1_SMH"] = df.total_d1_SMH - df.tradeable_d1_SMH
    df["in_default_sample"] = deep_dive.in_pool(df)
    df["filing_date"] = pd.to_datetime(df.filing_date).dt.date
    df["release_label"] = df.ticker + " " + df.fiscal_period.fillna("") + " (" + df.filing_date.astype(str) + ")"
    cols = ["release_id", "ticker", "release_label", "filing_date", "acceptance_et", "session", "timing_flag",
            "day0", "segment", "fiscal_period", "revenue_musd", "gross_margin_gaap_pct", "eps_diluted_gaap",
            "eps_diluted_non_gaap", "rev_outcome", "next_q_rev_guide_low_musd", "next_q_rev_guide_high_musd",
            "next_q_rev_guide_mid_musd", "seq_guide_dir", "guidance_direction_claude", "tone", "tone_evidence",
            "one_off", "one_off_claude", "one_off_description", "in_default_sample", "volume_ratio",
            "total_d1_SMH", "tradeable_d1_SMH", "gap_d1_SMH", "total_d20_SMH", "tradeable_d20_SMH",
            "total_d1_SPY", "tradeable_d1_SPY", "total_d20_SPY", "tradeable_d20_SPY", "exhibit_url"]
    return df[cols]


def reactions_long(conn) -> pd.DataFrame:
    return pd.DataFrame([dict(r) for r in conn.execute(
        "SELECT release_id, measure, benchmark, horizon AS horizon_days, value FROM reactions "
        "ORDER BY release_id, measure, benchmark, horizon")])


def guidance(conn) -> pd.DataFrame:
    df = pd.DataFrame([dict(r) for r in conn.execute(
        "SELECT g.item_id, g.release_id, r.ticker, g.metric, g.basis, g.period, g.low, g.high, g.unit, "
        "(SELECT fiscal_period FROM actuals a WHERE a.release_id=g.release_id LIMIT 1) AS published_in_quarter, "
        "c.outcome, c.actual_release_id, c.actual_value, c.note "
        "FROM guidance_items g JOIN releases r USING(release_id) LEFT JOIN credibility c USING(item_id)")])
    df["target_quarter"] = [credibility.target_quarter(p, q) for p, q in zip(df.period, df.published_in_quarter)]
    df["mid"] = (df.low + df.high) / 2
    df["is_scored"] = df.outcome.isin(["beat", "met", "missed"])
    return df


def scorecard(guid: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (t, m, b), x in guid[guid.is_scored].groupby(["ticker", "metric", "basis"]):
        n = len(x)
        beat, met, missed = ((x.outcome == o).sum() for o in ("beat", "met", "missed"))
        enough = n >= config.MIN_GROUP_N
        rows.append({"ticker": t, "metric": m, "basis": b, "n_scored": n, "beat": beat, "met": met, "missed": missed,
                     "beat_rate": beat / n if enough else np.nan,
                     "met_or_beat_rate": (beat + met) / n if enough else np.nan,
                     "data_note": "" if enough else "not enough data (n < 10)"})
    return pd.DataFrame(rows)


def themes(ext: dict) -> pd.DataFrame:
    return pd.DataFrame([{"release_id": r, "theme": t} for r, d in ext.items() for t in d.get("themes", [])])


def leadership(conn) -> pd.DataFrame:
    from src import leadership as lead

    tickers = [r["ticker"] for r in conn.execute("SELECT ticker FROM companies")]
    rows = []
    for ev in lead.events(conn, tickers):
        for c in ev["changes"]:
            rows.append({"ticker": ev["ticker"], "filing_date": ev["filing_date"], "accession": ev["accession"],
                         "event_tier": ev["tier"], "person": c["person"], "roles": c["roles"],
                         "change": c["change"], "interim": c["interim"], "origin": c["origin"],
                         "timing": c["timing"], "effective_date": c["effective_date"],
                         "reason_stated": c["reason_stated"], "change_tier": c["tier"],
                         "label": "case study (exploratory)"})
    return pd.DataFrame(rows)


def _cached_prices(tickers) -> dict:
    """Prices from the local cache only (never downloads). Missing tickers are left out."""
    from src.prices import load_cached

    out = {}
    for t in tickers:
        df = load_cached(t)
        if df is not None and len(df):
            out[t] = df
    return out


def leadership_case_studies(conn) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Case-study tables: one row per leadership event, and a per-company timeline.

    events: who changed, announcement-day reaction (total excess vs SMH, day 0 and day 1, flagged
    'confounded' when filed on an earnings day), and the company's revenue-guide results and tone
    for up to 4 releases before vs. after (guides counted on the side that PUBLISHED them).
    """
    from src import leadership as lead
    from src import universe

    tickers = [r["ticker"] for r in conn.execute("SELECT ticker FROM companies")]
    evs = lead.events(conn, tickers)
    rt = lead.release_frame(conn, tickers)
    main_bench, _ = universe.benchmarks()
    px = _cached_prices({e["ticker"] for e in evs} | {main_bench})
    bench = px.pop(main_bench, None)
    ev_rows, tl_rows = [], []
    for e in evs:
        r = (lead.announcement_reaction(conn, e, px, bench) if bench is not None
             else {"d0": None, "d1": None, "confounded": None})
        ba = lead.before_after(rt, e)
        prim = [c for c in e["changes"] if c["tier"] == "primary"] or e["changes"]
        row = {"event_id": e["accession"], "ticker": e["ticker"], "filing_date": e["filing_date"],
               "tier": e["tier"], "label": "case study (exploratory)",
               "summary": "; ".join(f"{c['person']}: {c['roles'].upper().replace(',', '+')} {c['change']}"
                                    f" ({c['interim']}, {c['origin']}, {c['timing']})" for c in prim),
               "n_changes": len(e["changes"]),
               "announce_total_d0_SMH": r.get("d0"), "announce_total_d1_SMH": r.get("d1"),
               "announce_confounded_by_earnings": r.get("confounded")}
        for side in ("before", "after"):
            b = ba[side]
            row.update({f"{side}_releases": b["n_releases"], f"{side}_guides_scored": b["guides_scored"],
                        f"{side}_beat": b["beat"], f"{side}_met": b["met"], f"{side}_missed": b["missed"],
                        f"{side}_tone": ", ".join(f"{k} {v}" for k, v in b["tone"].items())})
        ev_rows.append(row)
        tl_rows.append({"ticker": e["ticker"], "date": e["filing_date"], "kind": f"leadership ({e['tier']})",
                        "event_id": e["accession"], "release_id": None, "detail": row["summary"],
                        "rev_outcome": None, "tone": None})
    for x in rt.itertuples():
        tl_rows.append({"ticker": x.ticker, "date": x.acceptance_et[:10], "kind": "earnings release",
                        "event_id": None, "release_id": x.release_id,
                        "detail": f"{x.fiscal_period}: revenue vs prior guide "
                                  f"{x.rev_outcome if isinstance(x.rev_outcome, str) else 'n/a'}, tone {x.tone}",
                        "rev_outcome": x.rev_outcome, "tone": x.tone})
    tl = pd.DataFrame(tl_rows).sort_values(["ticker", "date", "kind"]).reset_index(drop=True)
    tl["order_in_company"] = tl.groupby("ticker").cumcount() + 1
    return pd.DataFrame(ev_rows), tl


def group_summary(rt: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for view, d in (("default (one-offs left out)", rt[deep_dive.in_pool(rt)]),
                    ("with one-offs", rt[rt.session.isin(["bmo", "amc"])])):
        for dim, (dlab, kind) in SUMMARY_DIMS.items():
            groups = [("all", d)] if dim == "all" else list(d.dropna(subset=[dim]).groupby(dim))
            for gval, x in groups:
                for m, mlab in SUMMARY_METRICS.items():
                    n, mu, lo, hi = deep_dive.fast_cluster_mean(x, m)
                    rows.append({"view": view, "dimension": dlab, "group": str(gval), "kind": kind,
                                 "metric": mlab, "n": n, "mean": mu, "ci95_lo": lo, "ci95_hi": hi,
                                 "n_companies": x.dropna(subset=[m]).ticker.nunique(),
                                 "display": ("not enough data" if n < config.MIN_GROUP_N else
                                             f"{mu * 100:+.1f}% [{lo * 100:+.1f}%, {hi * 100:+.1f}%] (n={n})")})
    return pd.DataFrame(rows)


PRIMARY_DIFFS = [  # (question, label, column, group A test, A label, B label)
    ("P1", "Revenue beat vs. met or missed", "rev_outcome", lambda v: v == "beat", "beat", "met or missed"),
    ("P2", "Next-quarter guide up vs. flat or down", "seq_guide_dir", lambda v: v == "up", "up", "flat or down"),
]


def primary_differences(rt: pd.DataFrame) -> pd.DataFrame:
    """The headline comparisons of the pre-registered questions, with company-clustered intervals."""
    rows = []
    for view, d in (("default (one-offs left out)", rt[deep_dive.in_pool(rt)]),
                    ("with one-offs", rt[rt.session.isin(["bmo", "amc"])])):
        for q, lab, col, test, a_lab, b_lab in PRIMARY_DIFFS:
            x = d.dropna(subset=[col])
            mask = x[col].map(test).astype(bool)
            for m, mlab in SUMMARY_METRICS.items():
                na, nb, diff, lo, hi = deep_dive.fast_cluster_diff(x, m, mask)
                enough = not np.isnan(diff)
                rows.append({"question": q, "comparison": lab, "view": view, "metric": mlab,
                             "group_a": a_lab, "n_a": na, "group_b": b_lab, "n_b": nb,
                             "difference": diff, "ci95_lo": lo, "ci95_hi": hi,
                             "interval_excludes_zero": bool(enough and (lo > 0 or hi < 0)),
                             "display": ("not enough data" if not enough else
                                         f"{diff * 100:+.1f}% [{lo * 100:+.1f}%, {hi * 100:+.1f}%]")})
    return pd.DataFrame(rows)


def headline_results(rt: pd.DataFrame, diffs: pd.DataFrame) -> pd.DataFrame:
    """One row per pre-registered question: the primary measure with n and 95% interval.

    P1 and P2 come from primary_differences (default view); P3 is recomputed with stats.p3, the
    same code as the main report."""
    from src import stats

    rows = []
    for q, metric, text in (("P1", "Tradeable day 20 vs SMH", "Beat own revenue guide minus met-or-missed, "
                                                                 "tradeable day-20 excess return"),
                            ("P2", "Tradeable day 1 vs SMH", "Next-quarter guide up minus flat-or-down, "
                                                                "tradeable day-1 excess return"),
                            ("P2", "Total day 1 vs SMH", "Next-quarter guide up minus flat-or-down, "
                                                            "total day-1 excess return")):
        x = diffs[(diffs.question == q) & (diffs.metric == metric) & diffs.view.str.startswith("default")].iloc[0]
        rows.append({"question": q, "result": text, "estimate": x.difference, "ci95_lo": x.ci95_lo,
                     "ci95_hi": x.ci95_hi, "n": f"{x.n_a} vs {x.n_b}",
                     "interval_excludes_zero": x.interval_excludes_zero, "display": x.display})
    p3 = stats.p3(stats.base_sample(rt, include_one_offs=False))
    for key, text, n in (("share", "Share of the day-1 total move already in the opening price", p3["n"]),
                         ("continuation", "Open to day 20, average move in the opening gap's direction "
                                          "(+ = continued, - = reversed)", p3["n20"])):
        est, lo, hi = p3[key]
        rows.append({"question": "P3", "result": text, "estimate": est, "ci95_lo": lo, "ci95_hi": hi, "n": str(n),
                     "interval_excludes_zero": bool(lo is not None and (lo > 0 or hi < 0)),
                     "display": "not enough data" if lo is None else
                     f"{est * 100:+.1f}% [{lo * 100:+.1f}%, {hi * 100:+.1f}%]"})
    return pd.DataFrame(rows)


def exploratory_checks(rt: pd.DataFrame) -> pd.DataFrame:
    """EXPLORATORY: P1 within companies that have both beat and met releases (stats.p1_within_company)."""
    from src import stats

    rows = []
    for col, lab in (("tradeable_d20_SMH", "Tradeable day 20 vs SMH"), ("tradeable_d1_SMH", "Tradeable day 1 vs SMH")):
        o = stats.p1_within_company(rt, col)
        for kind in ("raw", "within"):
            est, lo, hi = o[kind]
            rows.append({"check": "P1 within company (exploratory)", "metric": lab,
                         "version": "same companies, pooled" if kind == "raw" else "each company's own average removed",
                         "companies": o["companies"], "n_beat": o["n_beat"], "n_met_or_missed": o["n_other"],
                         "difference": est, "ci95_lo": lo, "ci95_hi": hi,
                         "interval_excludes_zero": bool(lo > 0 or hi < 0),
                         "display": f"{est * 100:+.1f}% [{lo * 100:+.1f}%, {hi * 100:+.1f}%]"})
    return pd.DataFrame(rows)


def accuracy(conn) -> pd.DataFrame:
    from src.handcheck import LABELS

    rows = []
    for r in conn.execute("SELECT field, SUM(agree=1) right_n, SUM(agree IS NOT NULL) n FROM handcheck GROUP BY field"):
        rows.append({"field": LABELS.get(r["field"], r["field"]), "right": r["right_n"], "n": r["n"],
                     "accuracy": r["right_n"] / r["n"] if r["n"] else np.nan,
                     "reviewer": "spot-checked by the owner"})
    return pd.DataFrame(rows)


DICTIONARY = [
    ("ALL", "*", DISCLAIMER),
    ("ALL", "returns", "Decimals: 0.012 = +1.2%. Excess return = stock minus benchmark (SMH main, SPY check) "
                       "over the same window."),
    ("companies", "ticker", "Company ticker; joins to every other table."),
    ("companies", "segment", "Business group used in the study (e.g. fabless, equipment, idm)."),
    ("companies", "pilot", "1 = one of the 8 pilot companies the method was built on."),
    ("releases", "release_id", "One earnings release (8-K Item 2.02 exhibit). Key for reactions, themes, deep dive."),
    ("releases", "session", "bmo = before the open, amc = after the close, intraday = during market hours "
                            "(SEC acceptance time, New York)."),
    ("releases", "rev_outcome", "Revenue in THIS release vs. the revenue guide given one quarter earlier: "
                                "beat (above range), met (inside), missed (below). Blank = not scorable."),
    ("releases", "seq_guide_dir", "Next-quarter revenue guide midpoint vs. revenue just reported: "
                                  "up / flat (within ±1%) / down."),
    ("releases", "tone", "Claude's read of management tone: confident / neutral / cautious. tone_evidence is the quote."),
    ("releases", "one_off", "Major one-off under the written rule (METHODOLOGY 4). Left out of the default view."),
    ("releases", "one_off_claude", "Claude's raw flag (the candidate list the rule was applied to)."),
    ("releases", "in_default_sample", "TRUE if the release is in the default view: before open or after "
                                      "close, and not a one-off."),
    ("releases", "total_d1_SMH", "Total: from the last close before the release to the close of day 1."),
    ("releases", "tradeable_d1_SMH", "Tradeable: from the first market open after the release to the close of "
                                     "day 1 (what a reader could actually have gotten)."),
    ("releases", "gap_d1_SMH", "Opening gap = total day 1 minus tradeable day 1 (the part already priced in "
                               "at the open)."),
    ("releases", "*_d20_*", "Same measures to the close 20 trading days after day 0."),
    ("prices", "close", "Daily closing price, $ (Yahoo Finance via the local price cache; free, no AI)."),
    ("prices", "index_company", "Close indexed to 100 on the first day; index_bench is the same for SMH."),
    ("prices", "relative_to_bench", "Company index / SMH index x 100: above 100 = ahead of the chip ETF since the start."),
    ("prices", "release_close", "Close on an earnings release's day 0 (blank on other days); used as the chart marker."),
    ("releases", "volume_ratio", "Day-0 volume / average volume of the 30 sessions before."),
    ("reactions_long", "*", "Every reaction measure in long form: measure (total/tradeable), benchmark "
                            "(SMH/SPY/raw), horizon_days (0, 1, 5, 20)."),
    ("guidance", "*", "One row per guidance number. outcome = beat/met/missed/pending/not_comparable; "
                      "note says why when not scored. Only single-quarter guides are scored."),
    ("company_scorecard", "*", "Per company, metric and basis (GAAP / non-GAAP): scored guides and outcomes. Rates are blank when "
                               "n < 10 (not enough data)."),
    ("group_summary", "*", "Pre-computed group averages with n and 95% company-clustered bootstrap interval. "
                           "kind = primary or exploratory. Use 'display' for cards; never average 'mean' again."),
    ("primary_differences", "*", "Headline comparisons of the pre-registered questions P1 and P2 (group A "
                                 "minus group B) with n and 95% interval. interval_excludes_zero = TRUE means "
                                 "the difference is clear at the 95% level."),
    ("headline_results", "*", "One row per pre-registered question (P1, P2, P3) with the primary measure, n, "
                              "95% interval and a ready-made display string. Default view (one-offs out)."),
    ("exploratory_checks", "*", "EXPLORATORY robustness check: P1 (beat vs. met-or-missed) using only "
                                "companies with both kinds of release, before and after removing each "
                                "company's own average. Shows how much of P1 is a between-company split."),
    ("deepdive_context", "*", "Per release: comparison averages that LEAVE THAT RELEASE OUT, by group "
                              "(all / same rev_outcome / same seq_guide_dir) and metric, with n and interval; "
                              "plus the company's track record known before the release."),
    ("deepdive_context", "prior_*", "Revenue guides of this company whose result was known before this release."),
    ("themes", "*", "One row per theme Claude tagged in a release (for slicers)."),
    ("leadership_changes", "*", "CEO/CFO (primary) and COO/president (secondary) changes from 8-K Item 5.02. "
                                "Case studies only: too few to generalize."),
    ("leadership_events", "*", "One row per leadership event (case study): who changed, announcement-day "
                               "total excess return vs SMH (day 0, day 1; confounded = filed on an earnings "
                               "day), and revenue-guide results and tone for up to 4 releases before vs. after."),
    ("leadership_timeline", "*", "Each company's earnings releases and leadership events in date order "
                                 "(kind tells which). For the case-study timeline visual."),
]


def daily_prices(rel: pd.DataFrame, bench: str = "SMH") -> pd.DataFrame:
    """Daily closes per company from the local price cache (free, never downloads), with the
    benchmark close, both indexed to 100 on the first shared day, and earnings days marked.
    release_close is filled only on a release's day 0, so charts can draw it as a marker."""
    px = {k: (v if "Date" in v.columns else v.rename_axis("Date").reset_index())
          for k, v in _cached_prices(set(rel.ticker) | {bench}).items()}
    if bench not in px:
        return pd.DataFrame()
    b = px[bench][["Date", "Close"]].rename(columns={"Close": "bench_close"})
    day0 = rel[["ticker", "day0", "release_label"]].dropna(subset=["day0"])
    out = []
    for t in sorted(set(rel.ticker)):
        if t not in px:
            continue
        d = px[t][["Date", "Close"]].merge(b, on="Date", how="inner").sort_values("Date")
        if d.empty:
            continue
        d["ticker"] = t
        d["index_company"] = d.Close / d.Close.iloc[0] * 100
        d["index_bench"] = d.bench_close / d.bench_close.iloc[0] * 100
        d["relative_to_bench"] = d.index_company / d.index_bench * 100
        d["Date"] = pd.to_datetime(d.Date).dt.strftime("%Y-%m-%d")
        d = d.merge(day0[day0.ticker == t].drop(columns="ticker").drop_duplicates("day0"),
                    left_on="Date", right_on="day0", how="left").drop(columns="day0")
        d["release_close"] = d.Close.where(d.release_label.notna())
        out.append(d)
    df = pd.concat(out, ignore_index=True).rename(columns={"Date": "date", "Close": "close"})
    df[["close", "bench_close", "index_company", "index_bench", "relative_to_bench", "release_close"]] = \
        df[["close", "bench_close", "index_company", "index_bench", "relative_to_bench", "release_close"]].round(2)
    return df[["ticker", "date", "close", "bench_close", "index_company", "index_bench", "relative_to_bench",
               "release_label", "release_close"]]


def write_all(conn, iters: int = config.BOOTSTRAP_ITERATIONS) -> dict[str, int]:
    OUT.mkdir(parents=True, exist_ok=True)
    ext = _ext(conn)
    rt = credibility.release_table(conn, pilot_only=False)
    guid = guidance(conn)
    ctx = deep_dive.build(conn, iters=iters)
    lead_ev, lead_tl = leadership_case_studies(conn)
    diffs = primary_differences(rt)
    # the flat release tables in data/exports/ (same as `python -m src.stats` writes)
    rt.to_csv(config.EXPORT_DIR / "all_release_table.csv", index=False)
    credibility.release_table(conn, pilot_only=True).to_csv(config.EXPORT_DIR / "pilot_release_table.csv",
                                                            index=False)
    tables = {
        "companies": companies(conn),
        "releases": releases(conn, rt, ext),
        "reactions_long": reactions_long(conn),
        "guidance": guid,
        "company_scorecard": scorecard(guid),
        "group_summary": group_summary(rt),
        "primary_differences": diffs,
        "headline_results": headline_results(rt, diffs),
        "exploratory_checks": exploratory_checks(rt),
        "deepdive_context": ctx,
        "themes": themes(ext),
        "leadership_changes": leadership(conn),
        "leadership_events": lead_ev,
        "leadership_timeline": lead_tl,
    }
    tables["prices"] = daily_prices(tables["releases"])
    for name, df in tables.items():
        df.to_csv(OUT / f"{name}.csv", index=False)
    with open(OUT / "data_dictionary.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["table", "column", "meaning"])
        w.writerows(DICTIONARY)
    return {k: len(v) for k, v in tables.items()}


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.parse_args()
    counts = write_all(db.connect())
    for k, v in counts.items():
        print(f"  {k + '.csv':<26}{v:>6} rows")
    print(f"Wrote {len(counts) + 1} files to {OUT}")
    print(DISCLAIMER)


if __name__ == "__main__":
    main()

"""Reviewer follow-ups (2026-12-07). EXPLORATORY: none of this changes the locked P1-P3 answers.

1. How the P3 "share priced in" is computed, next to two alternative formulas.
2. Revenue surprise relative to the company's OWN earlier surprises (no look-ahead) vs. returns.
3. Robustness: beta-adjusted excess returns (beta vs. SMH from trading days -250 to -30 before
   each release), and P1-P3 rerun on them.
4. Why the within-company P1 check has 13 companies at day 20 but 14 at day 1.
5. The sample funnel from all releases to the P1 day-20 comparison.

Run:  python -m src.review_checks          -> docs/REVIEW_CHECKS.md
Free: reads the local database and export files; longer price history for the betas is
downloaded once from Yahoo Finance into data/cache/prices_beta/ (separate from the main price
cache, so the existing reactions are not touched).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

import config
from src import db, stats
from src.stats import ci_txt, cluster_ci, pct

BETA_CACHE = config.DATA_DIR / "cache" / "prices_beta"
OUT = config.ROOT / "docs" / "REVIEW_CHECKS.md"
BETA_START, BETA_END = 250, 30          # trading days before day 0
MIN_BETA_OBS = 120


def release_table() -> pd.DataFrame:
    df = pd.read_csv(config.EXPORT_DIR / "all_release_table.csv")
    rel = pd.read_csv(config.EXPORT_DIR / "powerbi" / "releases.csv")[["release_id", "day0", "filing_date"]]
    return df.merge(rel, on="release_id", how="left")


def default_view(df: pd.DataFrame) -> pd.DataFrame:
    return stats.base_sample(df, include_one_offs=False)


# --------------------------------------------------------------------------------------------
# 1. P3 formulas
# --------------------------------------------------------------------------------------------
def p3_formulas(d: pd.DataFrame) -> dict:
    d = d.dropna(subset=["total_d1_SMH", "tradeable_d1_SMH"]).copy()
    d["gap"] = d.total_d1_SMH - d.tradeable_d1_SMH
    d["gap_aligned"] = d.gap * np.sign(d.total_d1_SMH)
    d["abs_total"] = d.total_d1_SMH.abs()

    def pooled_aligned(x):          # the published formula (sum / sum == mean / mean)
        den = x.abs_total.sum()
        return float(x.gap_aligned.sum() / den) if den else None

    def pooled_signed(x):           # total gaps / total day-1 moves, signs kept
        den = x.total_d1_SMH.sum()
        return float(x.gap.sum() / den) if den else None

    def median_ratio(x):            # typical single-release ratio
        r = x.gap_aligned / x.abs_total
        return float(r.median()) if len(r) else None

    ratio = d.gap_aligned / d.abs_total
    return {"n": len(d),
            "published": cluster_ci(d, pooled_aligned),
            "signed": cluster_ci(d, pooled_signed),
            "median": cluster_ci(d, median_ratio),
            "sum_gap": float(d.gap.sum()), "sum_total": float(d.total_d1_SMH.sum()),
            "n_tiny": int((d.abs_total < 0.005).sum()),
            "ratio_min": float(ratio.min()), "ratio_max": float(ratio.max())}


# --------------------------------------------------------------------------------------------
# 2. Surprise vs. the company's own earlier surprises
# --------------------------------------------------------------------------------------------
def surprise_table(df: pd.DataFrame) -> pd.DataFrame:
    g = pd.read_csv(config.EXPORT_DIR / "powerbi" / "guidance.csv")
    g = g[(g.metric == "revenue") & g.outcome.isin(["beat", "met", "missed"])].copy()
    g["surprise"] = (g.actual_value - g.mid) / g.mid
    g = g.sort_values("item_id").drop_duplicates("actual_release_id", keep="last")
    s = df.merge(g[["actual_release_id", "surprise"]], left_on="release_id",
                 right_on="actual_release_id", how="left")
    s = s.sort_values(["ticker", "filing_date"])
    # average of the company's EARLIER surprises only (shift(1) = no look-ahead)
    s["prior_avg"] = s.groupby("ticker").surprise.transform(lambda x: x.shift(1).expanding().mean())
    s["prior_n"] = s.groupby("ticker").surprise.transform(lambda x: x.shift(1).expanding().count())
    s["rel_surprise"] = s.surprise - s.prior_avg
    return s


def _slope(col):
    def f(d):
        x = d.dropna(subset=["rel_surprise", col])
        if len(x) < config.MIN_GROUP_N or x.rel_surprise.var() == 0:
            return None
        return float(np.cov(x.rel_surprise, x[col])[0, 1] / x.rel_surprise.var())
    return f


def _corr(col):
    def f(d):
        x = d.dropna(subset=["rel_surprise", col])
        return float(x.rel_surprise.corr(x[col])) if len(x) >= config.MIN_GROUP_N else None
    return f


def relative_surprise(df: pd.DataFrame) -> dict:
    s = default_view(surprise_table(df)).dropna(subset=["rel_surprise"])
    out = {"n_releases": len(s), "n_companies": int(s.ticker.nunique()), "rows": []}
    for col, label in [("tradeable_d1_SMH", "Tradeable day 1"), ("tradeable_d20_SMH", "Tradeable day 20")]:
        x = s.dropna(subset=[col])
        out["rows"].append({"measure": label, "n": len(x), "companies": int(x.ticker.nunique()),
                            "slope": cluster_ci(x, _slope(col)), "corr": cluster_ci(x, _corr(col))})
    return out


# --------------------------------------------------------------------------------------------
# 3. Beta-adjusted excess returns
# --------------------------------------------------------------------------------------------
def long_prices(ticker: str, start: date, end: date) -> pd.DataFrame:
    f = BETA_CACHE / f"{ticker}.csv"
    if f.exists():
        return pd.read_csv(f, parse_dates=["Date"], index_col="Date")
    import yfinance as yf
    raw = yf.download(ticker, start=start.isoformat(), end=end.isoformat(), auto_adjust=True,
                      progress=False, actions=False)
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)
    df = raw[["Close"]].copy()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df.index.name = "Date"
    BETA_CACHE.mkdir(parents=True, exist_ok=True)
    df.to_csv(f)
    return df


def betas(df: pd.DataFrame) -> pd.Series:
    start, end = date(2023, 6, 1), date(2026, 12, 1)
    bench = long_prices("SMH", start, end).Close.pct_change()
    out = {}
    for t, g in df.groupby("ticker"):
        r = long_prices(t, start, end).Close.pct_change()
        both = pd.concat([r.rename("s"), bench.rename("b")], axis=1).dropna()
        idx = both.index
        for rid, d0 in zip(g.release_id, pd.to_datetime(g.day0)):
            p0 = idx.searchsorted(d0)
            w = both.iloc[max(p0 - BETA_START, 0):max(p0 - BETA_END, 0)]
            out[rid] = float(w.s.cov(w.b) / w.b.var()) if len(w) >= MIN_BETA_OBS else np.nan
    return pd.Series(out, name="beta")


def beta_adjusted(df: pd.DataFrame) -> pd.DataFrame:
    """Replace the *_SMH columns with stock - beta x SMH (same windows)."""
    conn = db.connect()
    r = pd.DataFrame([dict(x) for x in conn.execute(
        "SELECT release_id, measure, benchmark, horizon, value FROM reactions "
        "WHERE benchmark IN ('raw','SMH') AND horizon IN (1, 20)")])
    w = r.pivot_table(index="release_id", columns=["measure", "benchmark", "horizon"], values="value")
    b = betas(df)
    out = df.copy()
    out["beta"] = out.release_id.map(b)
    for m in ("total", "tradeable"):
        for h in (1, 20):
            raw = out.release_id.map(w[(m, "raw", h)])
            bench_raw = raw - out.release_id.map(w[(m, "SMH", h)])
            out[f"{m}_d{h}_SMH"] = raw - out.beta * bench_raw
    return out


def headline(d: pd.DataFrame) -> dict:
    p1, p2, p3 = stats.p1(d), stats.p2(d), stats.p3(d)
    return {"P1 beat minus met/missed, tradeable day 20": p1["rows"][0]["diff"],
            "P2 guide up minus flat/down, tradeable day 1": p2["rows"][0]["diff"],
            "P2 guide up minus flat/down, total day 1": p2["rows"][2]["diff"],
            "P3 share already in the opening price": ci_txt(*p3["share"]) + f" (n = {p3['n']})",
            "P3 open to day 20, in the gap's direction": ci_txt(*p3["continuation"]) + f" (n = {p3['n20']})"}


# --------------------------------------------------------------------------------------------
# 4 + 5. Company counts and funnel
# --------------------------------------------------------------------------------------------
def company_counts(df: pd.DataFrame) -> dict:
    d = default_view(df).dropna(subset=["rev_outcome"])
    out = {}
    for col in ("tradeable_d1_SMH", "tradeable_d20_SMH"):
        x = d.dropna(subset=[col])
        both = x.groupby("ticker").rev_outcome.apply(lambda s: (s == "beat").any() and (s != "beat").any())
        out[col] = set(both[both].index)
    return out


def funnel(df: pd.DataFrame) -> list[tuple[int, str]]:
    dv = default_view(df)
    scored = dv.dropna(subset=["rev_outcome"])
    d20 = scored.dropna(subset=["tradeable_d20_SMH"])
    return [(len(df), "earnings releases found in SEC filings (8-K Item 2.02), Sept 2024 to Nov 2026"),
            (len(dv), "default view: releases with a major one-off (for example a merger or a charge, under a written rule) left out"),
            (len(scored), "have a revenue promise from the quarter before to score (beat / met / missed)"),
            (len(d20), "also have 20 trading days of prices after the release (used for the main beat-vs-met test)")]


# --------------------------------------------------------------------------------------------
def main() -> None:
    df = release_table()
    dv = default_view(df)
    L = ["# Reviewer follow-up checks (EXPLORATORY)", "",
         "Added 2026-12-07 after an outside review. The three pre-registered questions (P1-P3) and their",
         "answers are unchanged; everything here is exploratory. Intervals: 95%, company-clustered",
         f"bootstrap, {config.BOOTSTRAP_ITERATIONS:,} draws, seed {config.RANDOM_SEED}. Default view unless stated.", ""]

    f = p3_formulas(dv)
    L += ["## 1. How \"64% already in the opening price\" is computed", "",
          "For each release: gap = total day-1 excess return minus tradeable day-1 excess return (the part",
          "of the move that happened between the last close and the first open). The published number is",
          "",
          "    share = sum over releases of (gap x sign of total day-1 move) / sum of |total day-1 move|",
          "",
          "This is already a ratio of totals, not an average of per-release ratios. Single-release ratios",
          f"are unstable: {f['n_tiny']} of {f['n']} releases moved less than 0.5% in total, and single ratios range from "
          f"{f['ratio_min']:.1f} to {f['ratio_max']:.1f}.", "",
          "| Formula | Estimate [95% interval] |", "|---|---|",
          f"| Published: aligned gaps / sizes of total moves | {ci_txt(*f['published'])} |",
          f"| Total gaps / total day-1 moves (signs kept) | {ci_txt(*f['signed'])} |",
          f"| Median of single-release ratios | {ci_txt(*f['median'])} |", "",
          f"Signed sums: gaps {pct(f['sum_gap'])}, day-1 moves {pct(f['sum_total'])} (added over {f['n']} releases). "
          "Because positive and negative moves cancel, the signed version divides by a small number and is "
          "the least reliable. The published, aligned version is the most reliable: it weights each release "
          "by how big its move was and cannot be dominated by near-zero moves.", ""]

    r = relative_surprise(df)
    L += ["## 2. Surprise compared with the company's own track record", "",
          "Relative surprise = this release's revenue result vs. the middle of its promise, minus the average",
          "of the same company's earlier results (earlier releases only, so no look-ahead; a company's first",
          f"scored release has no earlier average and is left out). n = {r['n_releases']} releases, "
          f"{r['n_companies']} companies.", "",
          "| Return | n | Slope (return per 1 point of relative surprise) | Correlation |", "|---|---|---|---|"]
    for row in r["rows"]:
        L.append(f"| {row['measure']} | {row['n']} | {_num(row['slope'])} | {_num(row['corr'])} |")
    L += ["", "A slope of +1.0 would mean a release 1% above its usual surprise moved the stock 1% more.", ""]

    ba = beta_adjusted(df)
    bdv = default_view(ba)
    cur, adj = headline(dv), headline(bdv)
    bb = ba.beta.dropna()
    L += ["## 3. Robustness: beta-adjusted excess returns", "",
          f"Excess return = stock return - beta x SMH return over the same window. Beta is estimated per release "
          f"from daily returns {BETA_START} to {BETA_END} trading days before day 0 (at least {MIN_BETA_OBS} days). "
          f"Betas: median {bb.median():.2f}, range {bb.min():.2f} to {bb.max():.2f}, {len(bb)} of {len(ba)} releases.", "",
          "| Result | Current (stock - SMH) | Beta-adjusted |", "|---|---|---|"]
    for k in cur:
        L.append(f"| {k} | {cur[k]} | {adj[k]} |")
    L.append("")

    cc = company_counts(df)
    d1, d20 = cc["tradeable_d1_SMH"], cc["tradeable_d20_SMH"]
    L += ["## 4. Why 14 companies at day 1 but 13 at day 20", "",
          "The within-company check keeps only companies with at least one beat AND one met-or-missed release.",
          "Day-20 returns exist only once 20 trading days have passed, so the most recent releases drop out at",
          f"day 20. That removes the only beat (or only met) release for: {', '.join(sorted(d1 - d20)) or 'none'}.",
          f"Day 1: {len(d1)} companies; day 20: {len(d20)} companies.", ""]

    L += ["## 5. Sample funnel", "", "| Releases | Step |", "|---|---|"]
    for n, why in funnel(df):
        L.append(f"| {n} | {why} |")
    L += ["", "Separately, 189 revenue promises were scored in total (all releases, before the default-view filters).", ""]
    OUT.write_text("\n".join(L))
    ba[["release_id", "ticker", "beta"] + [c for c in ba.columns if c.endswith("_SMH")]].to_csv(
        config.EXPORT_DIR / "beta_adjusted_release_table.csv", index=False)
    print("\n".join(L))


def _num(t):
    est, lo, hi = t
    if est is None:
        return "n/a"
    return f"{est:+.2f}" + ("" if lo is None else f" [{lo:+.2f}, {hi:+.2f}]")


if __name__ == "__main__":
    main()

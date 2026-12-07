"""Phase 4b: the three pre-registered questions (docs/METHODOLOGY.md, locked 2026-11-30).

Run:  python -m src.stats            (pilot: 8 companies; writes docs/PHASE4_PILOT_RESULTS.md)

Rules built in (CLAUDE.md 5): every average shows n; groups with n < MIN_GROUP_N say "not enough
data"; 95% intervals come from a company-clustered bootstrap (resample whole companies, because
one company's quarters resemble each other). Default view excludes major one-offs and
during-market / unclear timing; every result is repeated with one-offs included.

Returns are excess vs. SMH unless named otherwise; "tradeable" starts at the first open after
the release, "total" at the last close before it.
"""

from __future__ import annotations

import argparse

import numpy as np
import pandas as pd

import config
from src import credibility, db


# ---------------------------------------------------------------------------
# Company-clustered bootstrap
# ---------------------------------------------------------------------------
def _draws(companies: np.ndarray, iters: int, seed: int) -> list[np.ndarray]:
    rng = np.random.default_rng(seed)
    return [rng.choice(companies, size=len(companies), replace=True) for _ in range(iters)]


def cluster_ci(df: pd.DataFrame, stat, iters: int = config.BOOTSTRAP_ITERATIONS,
               seed: int = config.RANDOM_SEED, level: float = config.CONFIDENCE_LEVEL):
    """Point estimate and percentile CI of stat(df), resampling companies (column 'ticker')."""
    est = stat(df)
    groups = {t: g for t, g in df.groupby("ticker")}
    cos = np.array(sorted(groups))
    vals = []
    for pick in _draws(cos, iters, seed):
        v = stat(pd.concat([groups[t] for t in pick], ignore_index=True))
        if v is not None and np.isfinite(v):
            vals.append(v)
    if not vals:
        return est, None, None
    a = (1 - level) / 2
    return est, float(np.quantile(vals, a)), float(np.quantile(vals, 1 - a))


def _mean(col):
    def f(d):
        x = d[col].dropna()
        return float(x.mean()) if len(x) else None
    return f


def _diff(col, mask_col, a, b):
    """Mean of col where mask_col in a, minus mean where mask_col in b."""
    def f(d):
        x = d.loc[d[mask_col].isin(a), col].dropna()
        y = d.loc[d[mask_col].isin(b), col].dropna()
        return float(x.mean() - y.mean()) if len(x) and len(y) else None
    return f


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------
def pct(x, signed=True):
    return "n/a" if x is None or not np.isfinite(x) else (f"{x * 100:+.1f}%" if signed else f"{x * 100:.0f}%")


def ci_txt(est, lo, hi):
    if est is None:
        return "n/a"
    if lo is None:
        return pct(est)
    return f"{pct(est)} [{pct(lo)}, {pct(hi)}]"


def group_cell(d: pd.DataFrame, col: str) -> tuple[int, str, str]:
    """(n, mean with CI, median) or 'not enough data' when n < MIN_GROUP_N."""
    x = d[col].dropna()
    n = len(x)
    if n < config.MIN_GROUP_N:
        return n, "not enough data", "–"
    return n, ci_txt(*cluster_ci(d.dropna(subset=[col]), _mean(col))), pct(float(x.median()))


def diff_cell(d, col, mask_col, a, b) -> str:
    na = d.loc[d[mask_col].isin(a), col].notna().sum()
    nb = d.loc[d[mask_col].isin(b), col].notna().sum()
    if min(na, nb) < config.MIN_GROUP_N:
        return "not enough data"
    est, lo, hi = cluster_ci(d.dropna(subset=[col]), _diff(col, mask_col, a, b))
    clear = lo is not None and (lo > 0 or hi < 0)
    return ci_txt(est, lo, hi) + (" (interval excludes zero)" if clear else " (interval includes zero)")


# ---------------------------------------------------------------------------
# The questions
# ---------------------------------------------------------------------------
def base_sample(df: pd.DataFrame, include_one_offs: bool) -> pd.DataFrame:
    d = df[df.session.isin(["bmo", "amc"])]
    return d if include_one_offs else d[~d.one_off]


def p1(d: pd.DataFrame) -> dict:
    d = d.dropna(subset=["rev_outcome"]).copy()
    d["grp"] = np.where(d.rev_outcome == "beat", "beat", "met_or_missed")
    out = {"n_scored": len(d), "n_missed": int((d.rev_outcome == "missed").sum()),
           "n_met": int((d.rev_outcome == "met").sum()), "n_beat": int((d.rev_outcome == "beat").sum()),
           "rows": []}
    for col, label in [("tradeable_d20_SMH", "Tradeable day 20 (primary)"),
                       ("total_d20_SMH", "Total day 20"),
                       ("tradeable_d1_SMH", "Tradeable day 1"),
                       ("tradeable_d20_SPY", "Tradeable day 20 vs SPY (check)")]:
        row = {"measure": label}
        for g in ("beat", "met_or_missed"):
            row[g] = group_cell(d[d.grp == g], col)
        row["diff"] = diff_cell(d, col, "grp", ["beat"], ["met_or_missed"])
        out["rows"].append(row)
    # persistence: does the day-1 tradeable direction hold at day 20?
    pers = {}
    for g in ("beat", "met_or_missed"):
        x = d[d.grp == g].dropna(subset=["tradeable_d1_SMH", "tradeable_d20_SMH"])
        same = (np.sign(x.tradeable_d1_SMH) == np.sign(x.tradeable_d20_SMH))
        pers[g] = (len(x), float(same.mean()) if len(x) else None)
    out["persistence"] = pers
    return out


def p2(d: pd.DataFrame) -> dict:
    d = d.dropna(subset=["seq_guide_dir"]).copy()
    d["grp"] = np.where(d.seq_guide_dir == "up", "up", "flat_or_down")
    out = {"counts": d.seq_guide_dir.value_counts().to_dict(), "rows": []}
    for col, label in [("tradeable_d1_SMH", "Tradeable day 1"), ("tradeable_d20_SMH", "Tradeable day 20"),
                       ("total_d1_SMH", "Total day 1")]:
        row = {"measure": label}
        for g in ("up", "flat_or_down"):
            row[g] = group_cell(d[d.grp == g], col)
        row["diff"] = diff_cell(d, col, "grp", ["up"], ["flat_or_down"])
        out["rows"].append(row)
    up = d[d.grp == "up"].copy()
    up["tone_grp"] = np.where(up.tone == "cautious", "cautious", "not_cautious")
    out["tone_counts"] = up.tone.value_counts().to_dict()
    out["tone_rows"] = []
    for col, label in [("tradeable_d1_SMH", "Tradeable day 1"), ("tradeable_d20_SMH", "Tradeable day 20")]:
        row = {"measure": label}
        for g in ("cautious", "not_cautious"):
            row[g] = group_cell(up[up.tone_grp == g], col)
        row["diff"] = diff_cell(up, col, "tone_grp", ["cautious"], ["not_cautious"])
        out["tone_rows"].append(row)
    return out


def p3(d: pd.DataFrame) -> dict:
    """Share of the day-1 total move already in the opening price, and continue vs. reverse.

    share priced in = mean(gap x direction of total move) / mean(size of total move), where
    gap = total day 1 - tradeable day 1. A ratio of averages, because single-release ratios blow
    up when the total move is near zero.
    continuation = mean(tradeable day-20 excess x direction of the opening gap): positive means
    the stock kept moving the way it opened, negative means it gave the gap back.
    """
    d = d.dropna(subset=["total_d1_SMH", "tradeable_d1_SMH"]).copy()
    d["gap"] = d.total_d1_SMH - d.tradeable_d1_SMH
    d["gap_aligned"] = d.gap * np.sign(d.total_d1_SMH)
    d["abs_total"] = d.total_d1_SMH.abs()

    def share(x):
        den = x.abs_total.mean()
        return float(x.gap_aligned.mean() / den) if den else None

    out = {"n": len(d)}
    out["share"] = cluster_ci(d, share) if len(d) >= config.MIN_GROUP_N else (None, None, None)
    out["median_abs_gap"] = float(d.gap.abs().median()) if len(d) else None
    out["median_abs_tradeable_d1"] = float(d.tradeable_d1_SMH.abs().median()) if len(d) else None
    e = d.dropna(subset=["tradeable_d20_SMH"]).copy()
    e["cont"] = e.tradeable_d20_SMH * np.sign(e.gap)
    out["n20"] = len(e)
    out["continuation"] = (cluster_ci(e, _mean("cont")) if len(e) >= config.MIN_GROUP_N
                           else (None, None, None))
    out["same_dir_share"] = float((np.sign(e.gap) == np.sign(e.tradeable_d20_SMH)).mean()) if len(e) else None
    return out


def credibility_summary(conn, pilot_only: bool = True) -> pd.DataFrame:
    """Exploratory: per company, share of scored revenue guides beaten / met / missed."""
    rows = conn.execute(
        "SELECT r.ticker, c.outcome FROM credibility c JOIN guidance_items g USING(item_id) "
        "JOIN releases r ON r.release_id = g.release_id JOIN companies co ON co.ticker = r.ticker "
        "WHERE g.metric='revenue' AND c.outcome IN ('beat','met','missed')"
        + (" AND co.pilot=1" if pilot_only else "")).fetchall()
    df = pd.DataFrame([dict(x) for x in rows])
    t = df.pivot_table(index="ticker", columns="outcome", aggfunc="size", fill_value=0)
    for k in ("beat", "met", "missed"):
        if k not in t:
            t[k] = 0
    t["n"] = t[["beat", "met", "missed"]].sum(axis=1)
    return t[["n", "beat", "met", "missed"]].sort_values("beat", ascending=False)


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def _table(rows, groups, labels) -> list[str]:
    head = "| Measure | " + " | ".join(f"{l}: n, mean [95% CI], median" for l in labels) + " | Difference [95% CI] |"
    lines = [head, "|" + "---|" * (len(groups) + 2)]
    for r in rows:
        cells = [f"{r[g][0]}, {r[g][1]}, {r[g][2]}" for g in groups]
        lines.append(f"| {r['measure']} | " + " | ".join(cells) + f" | {r['diff']} |")
    return lines


def report(df: pd.DataFrame, conn, pilot_only: bool = True) -> str:
    n_cos = df.ticker.nunique()
    head = (["# Phase 4: pilot results (8 companies)", "",
             "**PILOT: 8 companies, not a finding.** These numbers test the pipeline and give a first look.",
             "They must not be used to change the locked questions."] if pilot_only else
            [f"# Primary questions: full run ({n_cos} companies)", "",
             "**Main results of the study** (questions locked 2026-11-30 in METHODOLOGY.md). A result is",
             "called clear only if its 95% interval excludes zero; with 3 questions, one could do so by chance."])
    L = head + ["Research tool, not investment advice:",
         "results describe what historically followed releases like these.", "",
         "Beat / met / missed is measured against the company's **own** prior guidance, not Wall Street",
         "consensus (we have no consensus data). Returns are excess vs. SMH unless labeled.",
         f"95% intervals: company-clustered bootstrap, 10,000 draws, seed 42 ({n_cos} companies resampled).",
         "Groups with n < 10 show \"not enough data\".", ""]
    tim = df.session.value_counts().to_dict()
    L += [f"Releases: {len(df)} (timing: {tim}). Major one-offs: {int(df.one_off.sum())} under the written "
          f"rule (METHODOLOGY 4; list in data/review/one_off_review.csv), from {int(df.one_off_claude.sum())} "
          "candidates Claude flagged.", ""]
    for inc in (False, True):
        d = base_sample(df, inc)
        tag = "Robustness check: one-offs included" if inc else "Default view: one-offs excluded"
        L += [f"## {tag} (n = {len(d)} releases)", ""]
        a = p1(d)
        L += ["### P1. Beat own revenue guide vs. met-or-missed", "",
              f"Scored releases: {a['n_scored']} (beat {a['n_beat']}, met {a['n_met']}, missed {a['n_missed']}; "
              f"miss rate {pct(a['n_missed'] / a['n_scored'], False) if a['n_scored'] else 'n/a'}). "
              "Misses are pooled with met as pre-registered.", ""]
        L += _table(a["rows"], ["beat", "met_or_missed"], ["Beat", "Met or missed"])
        pb, pm = a["persistence"]["beat"], a["persistence"]["met_or_missed"]
        L += ["", f"Day-1 direction still the same at day 20 (tradeable): beat {pct(pb[1], False)} of {pb[0]}, "
                  f"met-or-missed {pct(pm[1], False)} of {pm[0]} (50% = coin flip).", ""]
        b = p2(d)
        L += ["### P2. Next-quarter guide up vs. flat/down, and cautious tone", "",
              f"Sequential guide direction counts: {b['counts']}.", ""]
        L += _table(b["rows"], ["up", "flat_or_down"], ["Guide up", "Flat or down"])
        L += ["", f"Within guide-up releases, tone counts: {b['tone_counts']}.", ""]
        L += _table(b["tone_rows"], ["cautious", "not_cautious"], ["Cautious", "Not cautious"])
        c = p3(d)
        L += ["", "### P3. Already priced in", "",
              f"- Share of the day-1 total move already in the opening price: **{ci_txt(*c['share'])}** (n = {c['n']}).",
              f"- Typical size: opening gap {pct(c['median_abs_gap'], False)} vs. tradeable day-1 move "
              f"{pct(c['median_abs_tradeable_d1'], False)} (medians, ignoring direction).",
              f"- From the open to day 20, average move in the gap's direction: **{ci_txt(*c['continuation'])}** "
              f"(n = {c['n20']}; positive = continued, negative = reversed). Same direction "
              f"{pct(c['same_dir_share'], False)} of the time.", ""]
    L += ["## Exploratory: revenue-guide track record by company (not a primary question)", "",
          "| Company | Guides scored | Beat | Met | Missed |", "|---|---|---|---|---|"]
    for t, r in credibility_summary(conn, pilot_only).iterrows():
        L.append(f"| {t} | {r.n} | {r.beat} | {r.met} | {r.missed} |")
    L += ["", "With 3 primary questions, one interval could exclude zero by chance alone.", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--all", action="store_true", help="all companies, not just the pilot")
    args = ap.parse_args()
    conn = db.connect()
    df = credibility.release_table(conn, pilot_only=not args.all)
    config.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    name = "all" if args.all else "pilot"
    df.to_csv(config.EXPORT_DIR / f"{name}_release_table.csv", index=False)
    text = report(df, conn, pilot_only=not args.all)
    out = config.ROOT / "docs" / f"PHASE4_{name.upper()}_RESULTS.md"
    out.write_text(text)
    print(text)
    print(f"\nWrote {out} and {config.EXPORT_DIR / f'{name}_release_table.csv'}")


if __name__ == "__main__":
    main()


# ---------------------------------------------------------------------------
# Exploratory (added 2026-12-01, overnight Phase 7 prep): is P1 a within-company effect?
# ---------------------------------------------------------------------------
def p1_within_company(df: pd.DataFrame, col: str = "tradeable_d20_SMH") -> dict:
    """EXPLORATORY robustness check for P1, not pre-registered.

    Beat vs. met is largely a company split (some companies beat every guide, others meet every
    one), so the P1 difference could just be "companies that always beat drifted lower". This
    keeps only companies with at least one beat AND one met-or-missed release, subtracts each
    company's own average, and compares beat vs. met-or-missed on what is left.
    """
    from src.deep_dive import fast_cluster_diff, in_pool

    d = df[in_pool(df)].dropna(subset=["rev_outcome", col]).copy()
    both = d.groupby("ticker").rev_outcome.apply(lambda s: (s == "beat").any() and (s != "beat").any())
    d = d[d.ticker.map(both)]
    d["within"] = d[col] - d.groupby("ticker")[col].transform("mean")
    beat = d.rev_outcome == "beat"
    raw = fast_cluster_diff(d, col, beat)
    within = fast_cluster_diff(d, "within", beat)
    return {"companies": int(d.ticker.nunique()), "releases": len(d), "n_beat": raw[0], "n_other": raw[1],
            "raw": raw[2:], "within": within[2:]}

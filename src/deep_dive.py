"""Phase 6b: deep dive. Puts one release in context.

Run:
  python -m src.deep_dive NVDA               -> latest NVDA release, printed as a short report
  python -m src.deep_dive NVDA 2025-11-19    -> the release filed on that date
  python -m src.deep_dive NVDA --save        -> also writes docs/deep_dives/NVDA_<date>.md

Design choices (each one sentence, for interviews):
- Every comparison average LEAVES OUT the release being looked at (CLAUDE.md rule 3), so a
  release is never compared with a group that contains itself.
- The comparison pool is the default view of the primary questions: before-open or after-close
  releases, written-rule one-offs left out; the release itself can be anything.
- Comparison groups: all releases, releases with the same revenue result vs. the prior guide
  (beat / met / missed), and releases with the same next-quarter guide direction (up / flat / down).
- Averages come with n and a 95% interval from a company-clustered bootstrap; below n = 10 the
  average is replaced by "not enough data" (CLAUDE.md rule 5).
- "Track record going in" counts only guides whose result was known BEFORE this release, so it
  is what a reader could have known on the day (no look-ahead).
- The bootstrap is done once for all releases with the leave-one-out adjustment done in matrix
  form, so the whole table takes seconds instead of hours.
"""

from __future__ import annotations

import argparse
import json

import numpy as np
import pandas as pd

import config
from src import credibility, db

METRICS = {"total_d1_SMH": "Total day 1", "tradeable_d1_SMH": "Tradeable day 1",
           "tradeable_d20_SMH": "Tradeable day 20"}
GROUPS = {"all": None, "same_rev_outcome": "rev_outcome", "same_guide_dir": "seq_guide_dir"}
GROUP_LABELS = {"all": "All other releases", "same_rev_outcome": "Same result vs. guide",
                "same_guide_dir": "Same next-quarter guide direction"}


def draw_weights(companies: list[str], iters: int = config.BOOTSTRAP_ITERATIONS,
                 seed: int = config.RANDOM_SEED) -> np.ndarray:
    """iters x companies matrix: how many times each company was drawn in each bootstrap draw.

    Uses the same draws as stats.cluster_ci, so a mean computed as (W @ sums) / (W @ counts)
    gives exactly the interval cluster_ci would, only much faster."""
    from src.stats import _draws

    cos = np.array(sorted(companies))
    pos = {c: i for i, c in enumerate(cos)}
    W = np.zeros((iters, len(cos)))
    for b, pick in enumerate(_draws(cos, iters, seed)):
        for c in pick:
            W[b, pos[c]] += 1
    return W


def fast_cluster_mean(d: pd.DataFrame, col: str, iters: int = config.BOOTSTRAP_ITERATIONS,
                      seed: int = config.RANDOM_SEED) -> tuple[int, float, float, float]:
    """(n, mean, ci_lo, ci_hi) of d[col], company-clustered; same result as stats.cluster_ci."""
    d = d.dropna(subset=[col])
    n = len(d)
    if n < config.MIN_GROUP_N:
        return n, np.nan, np.nan, np.nan
    cos = sorted(d.ticker.unique())
    W = draw_weights(cos, iters, seed)
    g = d.groupby("ticker")[col]
    S, N = g.sum().reindex(cos).to_numpy(), g.count().reindex(cos).to_numpy(dtype=float)
    den = W @ N
    b = (W @ S)[den > 0] / den[den > 0]
    a = (1 - config.CONFIDENCE_LEVEL) / 2
    return n, float(S.sum() / N.sum()), float(np.quantile(b, a)), float(np.quantile(b, 1 - a))


def fast_cluster_diff(d: pd.DataFrame, col: str, mask: pd.Series,
                      iters: int = config.BOOTSTRAP_ITERATIONS, seed: int = config.RANDOM_SEED):
    """(n_a, n_b, diff, ci_lo, ci_hi): mean of col where mask minus mean where not mask.
    Same draws as stats.cluster_ci on d.dropna(subset=[col]), so it matches stats._diff."""
    keep = d[col].notna()
    d, mask = d[keep], mask[keep]
    na, nb = int(mask.sum()), int((~mask).sum())
    if min(na, nb) < config.MIN_GROUP_N:
        return na, nb, np.nan, np.nan, np.nan
    cos = sorted(d.ticker.unique())
    W = draw_weights(cos, iters, seed)

    def sums(m):
        g = d[m].groupby("ticker")[col]
        return (g.sum().reindex(cos).fillna(0).to_numpy(),
                g.count().reindex(cos).fillna(0).to_numpy(dtype=float))
    Sa, Na = sums(mask)
    Sb, Nb = sums(~mask)
    da, db_ = W @ Na, W @ Nb
    ok = (da > 0) & (db_ > 0)
    b = (W @ Sa)[ok] / da[ok] - (W @ Sb)[ok] / db_[ok]
    a = (1 - config.CONFIDENCE_LEVEL) / 2
    return na, nb, float(Sa.sum() / Na.sum() - Sb.sum() / Nb.sum()), float(np.quantile(b, a)), \
        float(np.quantile(b, 1 - a))


def in_pool(df: pd.DataFrame) -> pd.Series:
    """Default view of the primary questions: BMO/AMC, written-rule one-offs left out."""
    return df.session.isin(["bmo", "amc"]) & ~df.one_off.astype(bool)


def loo_context(df: pd.DataFrame, iters: int = config.BOOTSTRAP_ITERATIONS,
                seed: int = config.RANDOM_SEED) -> pd.DataFrame:
    """Leave-one-out comparison stats for every release.

    For release r, group g and metric m: mean of m over pool releases in r's group, excluding r,
    with n and a company-clustered 95% bootstrap interval. One set of company draws is shared by
    all rows: in each draw, a company's releases count as many times as the company was drawn.
    """
    df = df.reset_index(drop=True)
    comps = sorted(df.ticker.unique())
    cidx = df.ticker.map({c: i for i, c in enumerate(comps)}).to_numpy()
    W = draw_weights(comps, iters, seed)
    pool = in_pool(df).to_numpy()
    out = pd.DataFrame({"release_id": df.release_id})
    for gname, gcol in GROUPS.items():
        keys = pd.Series(["__all__"] * len(df)) if gcol is None else df[gcol]
        for m in METRICS:
            x = df[m].to_numpy(dtype=float)
            ok = pool & ~np.isnan(x) & keys.notna().to_numpy()
            n_col, mu, lo, hi = (np.full(len(df), np.nan) for _ in range(4))
            for v in keys.dropna().unique():
                sel = ok & (keys == v).to_numpy()
                S = np.bincount(cidx[sel], weights=x[sel], minlength=len(comps))
                N = np.bincount(cidx[sel], minlength=len(comps)).astype(float)
                WS, WN = W @ S, W @ N
                for r in np.where((keys == v).to_numpy())[0]:
                    own = 1.0 if sel[r] else 0.0
                    xr = x[r] if sel[r] else 0.0
                    n = N.sum() - own
                    n_col[r] = n
                    if n < config.MIN_GROUP_N:
                        continue
                    mu[r] = (S.sum() - xr * own) / n
                    den = WN - W[:, cidx[r]] * own
                    with np.errstate(invalid="ignore", divide="ignore"):
                        b = (WS - W[:, cidx[r]] * xr * own) / den
                    b = b[den > 0]
                    lo[r], hi[r] = np.percentile(b, [2.5, 97.5])
            p = f"{gname}__{m}"
            out[p + "__n"] = n_col
            out[p + "__mean"], out[p + "__ci_lo"], out[p + "__ci_hi"] = mu, lo, hi
    # where this release's tradeable day-20 move ranks among all OTHER pool releases (0-100)
    x = df.tradeable_d20_SMH.to_numpy(dtype=float)
    others = pool & ~np.isnan(x)
    rank = []
    for r in range(len(df)):
        o = others.copy()
        o[r] = False
        rank.append(np.nan if np.isnan(x[r]) or o.sum() < config.MIN_GROUP_N
                    else float((x[o] < x[r]).mean() * 100))
    out["pct_rank_tradeable_d20_vs_others"] = rank
    return out


def track_record_going_in(conn, df: pd.DataFrame) -> pd.DataFrame:
    """Per release: the company's revenue-guide results that were already known before it."""
    known = pd.DataFrame([dict(r) for r in conn.execute(
        "SELECT r.ticker, r.acceptance_et AS known_at, c.outcome FROM credibility c "
        "JOIN guidance_items g USING(item_id) JOIN releases r ON r.release_id = c.actual_release_id "
        "WHERE g.metric='revenue' AND c.outcome IN ('beat','met','missed')")])
    rows = []
    for _, x in df.iterrows():
        k = known[(known.ticker == x.ticker) & (known.known_at < x.acceptance_et)] if len(known) else known
        n = len(k)
        beat = int((k.outcome == "beat").sum()) if n else 0
        rows.append({"release_id": x.release_id, "prior_guides_scored": n, "prior_beat": beat,
                     "prior_met": int((k.outcome == "met").sum()) if n else 0,
                     "prior_missed": int((k.outcome == "missed").sum()) if n else 0,
                     "prior_beat_rate": beat / n if n >= config.MIN_GROUP_N else np.nan})
    return pd.DataFrame(rows)


def build(conn, iters: int = config.BOOTSTRAP_ITERATIONS) -> pd.DataFrame:
    df = credibility.release_table(conn, pilot_only=False)
    ctx = loo_context(df, iters=iters)
    tr = track_record_going_in(conn, df)
    return df[["release_id", "ticker", "acceptance_et"]].merge(tr, on="release_id").merge(ctx, on="release_id")


# ---------------------------------------------------------------------------
# One-release report
# ---------------------------------------------------------------------------
def _pct(x):
    return "n/a" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x * 100:+.1f}%"


def _money(v):
    return "n/a" if v is None else f"${v:,.0f}M"


def pick_release(df: pd.DataFrame, ticker: str, day: str | None) -> pd.Series:
    d = df[df.ticker == ticker.upper()].sort_values("acceptance_et")
    if d.empty:
        raise SystemExit(f"No releases for {ticker}.")
    if day:
        d = d[d.acceptance_et.str.startswith(day)]
        if d.empty:
            raise SystemExit(f"No {ticker} release on {day}. Dates: "
                             + ", ".join(df[df.ticker == ticker.upper()].acceptance_et.str[:10]))
    return d.iloc[-1]


def report(conn, ticker: str, day: str | None = None, iters: int = config.BOOTSTRAP_ITERATIONS) -> str:
    df = credibility.release_table(conn, pilot_only=False)
    r = pick_release(df, ticker, day)
    ctx = loo_context(df, iters=iters).set_index("release_id").loc[r.release_id]
    tr = track_record_going_in(conn, df[df.release_id == r.release_id]).iloc[0]
    ext = json.loads(conn.execute(
        "SELECT json FROM extractions WHERE release_id=? AND model=? AND prompt_version=? AND status='ok'",
        (r.release_id, config.EXTRACTION_MODEL, config.PROMPT_VERSION)).fetchone()["json"])
    rel = conn.execute("SELECT exhibit_url FROM releases WHERE release_id=?", (r.release_id,)).fetchone()
    rev = next((a["value"] for a in ext.get("actuals", []) if a["metric"] == "revenue"), None)
    prior_guide = conn.execute(
        "SELECT g.low, g.high, g.release_id FROM credibility c JOIN guidance_items g USING(item_id) "
        "WHERE c.actual_release_id=? AND g.metric='revenue'", (r.release_id,)).fetchone()
    nxt = next((g for g in ext.get("guidance_items", []) if g["metric"] == "revenue"
                and credibility.target_quarter(g["period"], ext.get("fiscal_period"))
                == credibility.next_q(ext.get("fiscal_period"))), None)

    L = [f"# Deep dive: {r.ticker} {ext.get('fiscal_period') or ''} (filed {r.acceptance_et[:10]})", "",
         "> Research tool, not investment advice. \"Beat / met / missed\" is versus the company's own "
         "prior guidance; there are no Wall Street consensus estimates here.", "",
         f"Source: {rel['exhibit_url']}", "", "## Said vs. delivered", ""]
    if prior_guide:
        L.append(f"- Revenue: {_money(rev)} vs. the guide of {_money(prior_guide['low'])}"
                 f"–{_money(prior_guide['high'])} given last quarter: **{r.rev_outcome or 'not scored'}**.")
    else:
        L.append(f"- Revenue: {_money(rev)}. No earlier revenue guide to compare with.")
    if nxt:
        L.append(f"- Next-quarter revenue guide: {_money(nxt['low'])}–{_money(nxt['high'])} "
                 f"({r.seq_guide_dir or 'n/a'} vs. revenue just reported).")
    else:
        L.append("- No next-quarter revenue guide in this release.")
    L.append(f"- Tone: **{r.tone}**. \"{ext.get('tone_evidence', '')}\"")
    if r.one_off:
        L.append(f"- Major one-off (written rule): {ext.get('major_one_off')}. Left out of the "
                 f"comparison groups' averages, as in the main results.")
    L += ["", "## Track record going in (known before this release)", ""]
    n = int(tr.prior_guides_scored)
    L.append(f"- {n} earlier revenue guides scored: {int(tr.prior_beat)} beat, {int(tr.prior_met)} met, "
             f"{int(tr.prior_missed)} missed." + ("" if n >= config.MIN_GROUP_N
                                                  else " (Beat rate not shown: n < 10.)"))
    L += ["", f"## Stock reaction ({r.session.upper() if isinstance(r.session, str) else 'n/a'}), "
              "excess vs. SMH", "",
          "| Measure | This release | Group (this release left out) | n | Average | 95% interval |",
          "|---|---|---|---|---|---|"]
    for m, mlab in METRICS.items():
        for g, glab in GROUP_LABELS.items():
            key = {"all": "", "same_rev_outcome": f" ({r.rev_outcome})" if r.rev_outcome else "",
                   "same_guide_dir": f" ({r.seq_guide_dir})" if r.seq_guide_dir else ""}[g]
            if g != "all" and not key:
                continue
            nn = ctx[f"{g}__{m}__n"]
            if np.isnan(nn):
                continue
            mean = ctx[f"{g}__{m}__mean"]
            avg = "not enough data" if np.isnan(mean) else _pct(mean)
            ci = "" if np.isnan(mean) else f"{_pct(ctx[f'{g}__{m}__ci_lo'])} to {_pct(ctx[f'{g}__{m}__ci_hi'])}"
            L.append(f"| {mlab} | {_pct(r[m])} | {glab}{key} | {int(nn)} | {avg} | {ci} |")
    L.append("")
    pr = ctx["pct_rank_tradeable_d20_vs_others"]
    if not np.isnan(pr):
        L.append(f"This release's tradeable day-20 move was larger than {pr:.0f}% of the other releases. ")
    gap = None if pd.isna(r.total_d1_SMH) or pd.isna(r.tradeable_d1_SMH) else r.total_d1_SMH - r.tradeable_d1_SMH
    L.append(f"Opening gap (total day 1 minus tradeable day 1): {_pct(gap)}."
             + (" Day-20 values are blank until 20 trading days have passed." if pd.isna(r.tradeable_d20_SMH) else ""))
    return "\n".join(L) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ticker")
    ap.add_argument("date", nargs="?", help="filing date YYYY-MM-DD (default: latest)")
    ap.add_argument("--save", action="store_true", help="also write docs/deep_dives/<ticker>_<date>.md")
    a = ap.parse_args()
    conn = db.connect()
    text = report(conn, a.ticker, a.date)
    print(text)
    if a.save:
        out = config.ROOT / "docs" / "deep_dives"
        out.mkdir(parents=True, exist_ok=True)
        day = text.split("filed ")[1][:10]
        (out / f"{a.ticker.upper()}_{day}.md").write_text(text)
        print(f"Saved {out / f'{a.ticker.upper()}_{day}.md'}")


if __name__ == "__main__":
    main()

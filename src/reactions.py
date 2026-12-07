"""Stock reactions to each release: total and tradeable, raw and excess vs. benchmarks.

For a release with day 0 = D, horizon h means the close h trading days after D (h=0 is D's close).
- total_h     = Close[D+h] / Close[prior close] - 1     (includes the overnight/pre-open jump)
- tradeable_h = Close[D+h] / Open[first open]  - 1      (what a reader could actually have gotten)
- excess vs. SMH (main) or SPY (secondary) = stock return - benchmark return over the SAME window.
  We use a simple difference rather than a regression "beta" model: it is transparent and easy
  to explain, and over 1-20 days the difference is small. This is noted as a choice in METHODOLOGY.
- already priced in = total_h - tradeable_h.
- volume ratio = day-0 volume / average volume of the 30 sessions before day 0.
If a horizon is in the future (or a price is missing) the value is left empty, never filled in.

Run:  python -m src.reactions --pilot --show 10
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, timedelta

import pandas as pd

import config
from src import db, universe
from src.timing import ReleaseTiming, classify, label, last_completed_session

MEASURES = ("total", "tradeable")


def _pos(df: pd.DataFrame, d: date) -> int | None:
    ts = pd.Timestamp(d)
    if ts not in df.index:
        return None
    return int(df.index.get_loc(ts))


def window_returns(df: pd.DataFrame, timing: ReleaseTiming,
                   horizons=config.REACTION_HORIZONS) -> dict[tuple[str, int], float | None]:
    """Raw returns for one ticker: {(measure, horizon): return or None}."""
    out: dict[tuple[str, int], float | None] = {(m, h): None for m in MEASURES for h in horizons}
    if timing.day0 is None:
        return out
    p0 = _pos(df, timing.day0)
    pc = _pos(df, timing.prior_close) if timing.prior_close else None
    po = _pos(df, timing.first_open) if timing.first_open else None
    if p0 is None:
        return out
    base_close = df["Close"].iloc[pc] if pc is not None else None
    base_open = df["Open"].iloc[po] if po is not None else None
    for h in horizons:
        ph = p0 + h
        if ph >= len(df):
            continue  # not happened yet / no data: stays None
        end = df["Close"].iloc[ph]
        if base_close is not None and pd.notna(base_close) and pd.notna(end):
            out[("total", h)] = float(end / base_close - 1)
        # tradeable needs the first open to be on or before the horizon close
        if base_open is not None and po is not None and po <= ph and pd.notna(base_open) and pd.notna(end):
            out[("tradeable", h)] = float(end / base_open - 1)
    return out


def excess(stock: dict, bench: dict) -> dict:
    return {k: (None if stock[k] is None or bench.get(k) is None else stock[k] - bench[k])
            for k in stock}


def volume_ratio(df: pd.DataFrame, day0: date | None, lookback: int = config.VOLUME_LOOKBACK_DAYS):
    if day0 is None:
        return None, None, None
    p0 = _pos(df, day0)
    if p0 is None or p0 < lookback:
        return None, None, None
    v0 = float(df["Volume"].iloc[p0])
    avg = float(df["Volume"].iloc[p0 - lookback:p0].mean())
    return v0, avg, (v0 / avg if avg else None)


@dataclass
class ReleaseReaction:
    release_id: str
    ticker: str
    timing: ReleaseTiming
    raw: dict
    vs_main: dict
    vs_secondary: dict
    volume: tuple


def compute(release_id: str, ticker: str, timing: ReleaseTiming, stock: pd.DataFrame,
            main_bench: pd.DataFrame, secondary_bench: pd.DataFrame) -> ReleaseReaction:
    raw = window_returns(stock, timing)
    return ReleaseReaction(
        release_id, ticker, timing, raw,
        excess(raw, window_returns(main_bench, timing)),
        excess(raw, window_returns(secondary_bench, timing)),
        volume_ratio(stock, timing.day0),
    )


def save(conn, rr: ReleaseReaction, main_name: str, secondary_name: str) -> None:
    t = rr.timing
    conn.execute(
        """UPDATE releases SET session=?, timing_flag=COALESCE(timing_flag, ?), day0=?,
               prior_close_date=?, first_open_date=? WHERE release_id=?""",
        (t.session, t.flag, t.day0 and t.day0.isoformat(), t.prior_close and t.prior_close.isoformat(),
         t.first_open and t.first_open.isoformat(), rr.release_id))
    for bench_name, values in (("raw", rr.raw), (main_name, rr.vs_main), (secondary_name, rr.vs_secondary)):
        for (measure, h), v in values.items():
            conn.execute("INSERT OR REPLACE INTO reactions VALUES (?,?,?,?,?)",
                         (rr.release_id, measure, bench_name, h, v))
    v0, avg, ratio = rr.volume
    conn.execute("INSERT OR REPLACE INTO release_volume VALUES (?,?,?,?)", (rr.release_id, v0, avg, ratio))


def _pct(x):
    return "   n/a" if x is None else f"{x * 100:+6.1f}%"


def main() -> None:
    from src.prices import get_prices

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--show", type=int, default=10)
    args = ap.parse_args()

    conn = db.connect()
    main_name, secondary_name = universe.benchmarks()
    tickers = list(universe.companies(pilot_only=args.pilot))
    rows = conn.execute(
        f"SELECT release_id, ticker, acceptance_et, timing_flag FROM releases WHERE ticker IN "
        f"({','.join('?' * len(tickers))}) ORDER BY ticker, acceptance_et", tickers).fetchall()
    if not rows:
        print("No releases in the DB yet. Run Phase 1 first: python -m src.fetch_releases --pilot")
        return

    dates = [r["acceptance_et"][:10] for r in rows if r["acceptance_et"]]
    start = date.fromisoformat(min(dates)) - timedelta(days=70)   # room for 30-day volume lookback
    end = last_completed_session()   # never today's unfinished bar
    benches = {b: get_prices(b, start, end) for b in (main_name, secondary_name)}
    stock_px, problems, results = {}, [], []
    for r in rows:
        tk = r["ticker"]
        if tk not in stock_px:
            try:
                stock_px[tk] = get_prices(tk, start, end)
            except Exception as exc:
                problems.append(f"{tk}: prices failed ({exc})")
                stock_px[tk] = None
        if stock_px[tk] is None:
            continue
        timing = classify(r["acceptance_et"])
        rr = compute(r["release_id"], tk, timing, stock_px[tk], benches[main_name], benches[secondary_name])
        save(conn, rr, main_name, secondary_name)
        results.append(rr)
    conn.commit()

    counts = pd.Series([label(rr.timing) for rr in results]).value_counts()
    print("Timing labels:", ", ".join(f"{k} {v}" for k, v in counts.items()))
    flagged = [rr for rr in results if rr.timing.flag]
    print(f"Flagged for timing review: {len(flagged)}")
    print(f"\n{'release':<6} {'accepted (ET)':<17} {'label':<14} {'day 0':<11} "
          f"{'total d1':>9} {'trade d1':>9} {'priced-in':>9} {'trade d20':>9}   (excess vs {main_name})")
    for rr in results[: args.show]:
        acc = conn.execute("SELECT acceptance_et FROM releases WHERE release_id=?", (rr.release_id,)).fetchone()[0]
        tot, trd = rr.vs_main[("total", 1)], rr.vs_main[("tradeable", 1)]
        gap = None if tot is None or trd is None else tot - trd
        print(f"{rr.ticker:<6} {acc[:16].replace('T', ' '):<17} {label(rr.timing):<14} {str(rr.timing.day0):<11} "
              f"{_pct(tot):>9} {_pct(trd):>9} {_pct(gap):>9} {_pct(rr.vs_main[('tradeable', 20)]):>9}")
    for p in problems:
        print("WARNING:", p)


if __name__ == "__main__":
    main()

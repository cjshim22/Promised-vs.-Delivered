"""Company universe per sector: tickers, CIKs, segments, pilot flags, peers.

Why: everything downstream asks "which companies?" through this module, so switching sector
is a config change, not a code change. CIKs (the SEC's company ids) are looked up from the
SEC's own ticker file rather than typed by hand, which avoids copy errors.

Run:  python -m src.universe            (looks up CIKs and saves companies to the DB)
"""

from __future__ import annotations

import argparse

import config
from src import db
from src.sec_client import SecClient


def companies(sector: str = config.ACTIVE_SECTOR, pilot_only: bool = False) -> dict[str, dict]:
    all_cos = config.SECTORS[sector]["companies"]
    if pilot_only:
        return {t: c for t, c in all_cos.items() if c["pilot"]}
    return dict(all_cos)


def benchmarks(sector: str = config.ACTIVE_SECTOR) -> tuple[str, str]:
    s = config.SECTORS[sector]
    return s["benchmark_etf"], s["secondary_benchmark"]


def validate_universe(sector: str = config.ACTIVE_SECTOR) -> list[str]:
    """Return a list of problems (empty if fine). Peers must be in the universe and not self."""
    problems = []
    cos = companies(sector)
    for t, c in cos.items():
        peers = c.get("peers", [])
        if not 3 <= len(peers) <= 4:
            problems.append(f"{t}: has {len(peers)} peers (expected 3-4)")
        for p in peers:
            if p == t:
                problems.append(f"{t}: lists itself as a peer")
            elif p not in cos:
                problems.append(f"{t}: peer {p} is not in the universe")
    n_pilot = sum(c["pilot"] for c in cos.values())
    if n_pilot != 8:
        problems.append(f"{n_pilot} pilot companies (expected 8)")
    return problems


def lookup_ciks(client: SecClient, tickers: list[str]) -> dict[str, dict]:
    """Map ticker -> {cik, name} using the SEC's company_tickers.json."""
    data = client.get_json(config.SEC_TICKERS_URL)
    by_ticker = {row["ticker"].upper(): row for row in data.values()}
    out = {}
    for t in tickers:
        row = by_ticker.get(t.upper())
        if row:
            out[t] = {"cik": int(row["cik_str"]), "name": row["title"]}
    return out


def save_companies(conn, client: SecClient, sector: str = config.ACTIVE_SECTOR) -> list[str]:
    """Save the universe to the DB. Returns tickers whose CIK could not be found."""
    cos = companies(sector)
    ciks = lookup_ciks(client, list(cos))
    missing = []
    for t, c in cos.items():
        info = ciks.get(t)
        if not info:
            missing.append(t)
        conn.execute(
            """INSERT OR REPLACE INTO companies (ticker, sector, cik, name, segment, pilot, peers)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (t, sector, info and info["cik"], info and info["name"], c["segment"],
             int(c["pilot"]), ",".join(c["peers"])),
        )
    # Companies removed from config.py (e.g. QRVO, replaced by DIOD) are dropped from the DB,
    # but only if nothing was downloaded for them yet, so no data is silently orphaned.
    placeholders = ",".join("?" * len(cos))
    conn.execute(
        f"""DELETE FROM companies WHERE sector=? AND ticker NOT IN ({placeholders})
            AND ticker NOT IN (SELECT DISTINCT ticker FROM filings)""",
        (sector, *cos),
    )
    conn.commit()
    return missing


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sector", default=config.ACTIVE_SECTOR)
    args = ap.parse_args()
    problems = validate_universe(args.sector)
    for p in problems:
        print("WARNING:", p)
    conn = db.connect()
    missing = save_companies(conn, SecClient(), args.sector)
    for row in conn.execute("SELECT ticker, cik, name, segment, pilot FROM companies ORDER BY ticker"):
        print(f"{row['ticker']:<5} CIK {row['cik'] or '??':>8}  {'PILOT ' if row['pilot'] else '      '}"
              f"{row['segment']:<10} {row['name'] or ''}")
    if missing:
        print("No CIK found for:", ", ".join(missing))


if __name__ == "__main__":
    main()

"""Find each company's earnings 8-Ks, pull the press release exhibit, clean it to text.

Steps per company:
1. Read the SEC submissions JSON (the company's full filing list).
2. Keep 8-Ks (and 8-K/As) that include Item 2.02 "Results of Operations and Financial Condition".
3. Open each filing's index page to (a) find the press release exhibit, usually EX-99.1, and
   (b) read the SEC "Accepted" timestamp as a cross-check on the JSON timestamp.
4. Clean the exhibit HTML into plain text, keeping tables as readable " | " rows.
5. Some Item 2.02 filings are not the quarterly release (e.g. a preliminary-results
   pre-announcement). When two land within 45 days, keep the one that looks like the full
   release and record why the other was skipped.

Run:  python -m src.fetch_releases --pilot --excerpts 2
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

import config
from src import db, universe
from src.sec_client import SecClient

ET = ZoneInfo(config.MARKET_TZ)
ARCHIVES = "https://www.sec.gov"
CLUSTER_DAYS = 45


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------
def parse_acceptance(raw: str | None) -> datetime | None:
    """Parse the submissions-JSON acceptanceDateTime into an America/New_York datetime.

    EDGAR writes it like "2025-08-27T16:21:05.000Z". Despite the trailing "Z", EDGAR's value
    is generally understood to be Eastern clock time, not UTC. We therefore read it as Eastern
    AND cross-check against the "Accepted" field on the filing index page (which is Eastern).
    If the two disagree the release is flagged `timing_unclear` instead of guessed.
    """
    if not raw:
        return None
    s = raw.rstrip("Z").split(".")[0]
    try:
        naive = datetime.fromisoformat(s)
    except ValueError:
        return None
    return naive.replace(tzinfo=ET)


def timing_flag(raw: str | None, idx_et: datetime | None) -> str | None:
    """None if the two SEC timestamps agree, else a 'timing_unclear' note.

    The submissions-JSON value ends in "Z". On real data (2026-12-01 check, 224 of 224 releases)
    it is UTC: it sits exactly 4 or 5 hours after the index page's Eastern time. Older notes
    assumed Eastern clock time. The two agree if EITHER reading matches the index time within
    2 minutes; the release time used everywhere is the index page's Eastern time."""
    acc_et = parse_acceptance(raw)
    if acc_et is None and idx_et is None:
        return "timing_unclear: no acceptance timestamp"
    if acc_et is None or idx_et is None:
        return None
    as_utc = acc_et.replace(tzinfo=timezone.utc).astimezone(ET)
    if min(abs((acc_et - idx_et).total_seconds()), abs((as_utc - idx_et).total_seconds())) <= 120:
        return None
    return f"timing_unclear: JSON {acc_et:%H:%M} (as written) vs index {idx_et:%H:%M} ET disagree"


def parse_index_accepted(html: str) -> datetime | None:
    soup = BeautifulSoup(html, "lxml")
    for head in soup.select("div.infoHead"):
        if head.get_text(strip=True).lower() == "accepted":
            info = head.find_next_sibling("div", class_="info")
            if info:
                try:
                    return datetime.strptime(info.get_text(strip=True), "%Y-%m-%d %H:%M:%S").replace(tzinfo=ET)
                except ValueError:
                    return None
    return None


# ---------------------------------------------------------------------------
# Filing list
# ---------------------------------------------------------------------------
def _rows_from_block(block: dict) -> list[dict]:
    keys = list(block.keys())
    n = len(block.get("accessionNumber", []))
    return [{k: block[k][i] for k in keys if i < len(block[k])} for i in range(n)]


def earnings_8k_candidates(client: SecClient, cik: int, since: date, refresh: bool = False) -> list[dict]:
    """All 8-K / 8-K/A filings with Item 2.02 filed on or after `since`, newest first."""
    sub = client.get_json(config.SEC_SUBMISSIONS_URL.format(cik=cik), refresh=refresh)
    rows = _rows_from_block(sub["filings"]["recent"])
    # Older filings live in extra pages; only fetch them if "recent" doesn't reach back far enough.
    oldest = min((r["filingDate"] for r in rows), default="9999")
    if oldest > since.isoformat():
        for extra in sub["filings"].get("files", []):
            if extra.get("filingTo", "") >= since.isoformat():
                page = client.get_json(f"https://data.sec.gov/submissions/{extra['name']}", refresh=refresh)
                rows += _rows_from_block(page)
    out = []
    for r in rows:
        items = [i.strip() for i in (r.get("items") or "").split(",")]
        if r.get("form") in ("8-K", "8-K/A") and config.EARNINGS_8K_ITEM in items and r["filingDate"] >= since.isoformat():
            out.append(r)
    return sorted(out, key=lambda r: r.get("acceptanceDateTime") or r["filingDate"], reverse=True)


def index_url(cik: int, accession: str) -> str:
    return f"{ARCHIVES}/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{accession}-index.htm"


# ---------------------------------------------------------------------------
# Exhibit detection
# ---------------------------------------------------------------------------
@dataclass
class Exhibit:
    type: str
    description: str
    url: str
    score: int = 0


def parse_index_documents(html: str) -> list[Exhibit]:
    soup = BeautifulSoup(html, "lxml")
    table = soup.find("table", class_="tableFile")
    docs = []
    if not table:
        return docs
    for tr in table.find_all("tr")[1:]:
        cells = tr.find_all("td")
        if len(cells) < 4:
            continue
        link = cells[2].find("a")
        if not link or not link.get("href"):
            continue
        href = link["href"].replace("/ix?doc=", "")
        url = href if href.startswith("http") else ARCHIVES + href
        docs.append(Exhibit(type=cells[3].get_text(strip=True).upper(),
                            description=cells[1].get_text(" ", strip=True), url=url))
    return docs


RELEASE_WORDS = re.compile(r"press release|earnings|results|financial results", re.I)
NOT_RELEASE_WORDS = re.compile(r"commentary|presentation|slides|transcript|supplemental", re.I)


def rank_exhibits(docs: list[Exhibit]) -> list[Exhibit]:
    """Score EX-99.x documents: description says 'press release/results' (+2), it's 99.1 (+1),
    it looks like CFO commentary or slides (-2). Non-HTML/text files are ignored."""
    cands = []
    for d in docs:
        if not d.type.startswith("EX-99"):
            continue
        if not re.search(r"\.(htm|html|txt)$", d.url, re.I):
            continue
        d.score = 0
        if RELEASE_WORDS.search(d.description):
            d.score += 2
        if d.type in ("EX-99.1", "EX-99.01", "EX-99"):
            d.score += 1
        if NOT_RELEASE_WORDS.search(d.description):
            d.score -= 2
        cands.append(d)
    return sorted(cands, key=lambda d: d.score, reverse=True)


# ---------------------------------------------------------------------------
# HTML -> text
# ---------------------------------------------------------------------------
def _cell_text(td) -> str:
    return re.sub(r"\s+", " ", td.get_text(" ", strip=True)).strip()


def clean_html(html: str) -> str:
    """Convert a press-release HTML file into readable plain text.

    Tables become one line per row with cells separated by " | ". EDGAR tables split "$", the
    number and ")" or "%" into separate cells, so those are glued back together.
    """
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "head"]):
        tag.decompose()
    for table in soup.find_all("table"):
        lines = []
        for tr in table.find_all("tr"):
            cells = [c for c in (_cell_text(td) for td in tr.find_all(["td", "th"])) if c]
            merged: list[str] = []
            for c in cells:
                if merged and (merged[-1] in ("$", "(", "$(") or c in (")", "%", ")%", "%)")):
                    merged[-1] = merged[-1] + c
                else:
                    merged.append(c)
            if merged:
                lines.append(" | ".join(merged))
        table.replace_with(soup.new_string("\n" + "\n".join(lines) + "\n"))
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "div", "li", "h1", "h2", "h3", "h4", "tr"]):
        block.append("\n")
    text = soup.get_text()
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


EARNINGS_MARKERS = re.compile(
    r"three months ended|quarter ended|fiscal (?:\d{4} )?(?:first|second|third|fourth) quarter|"
    r"(?:first|second|third|fourth) quarter (?:of )?(?:fiscal )?\d{4}|q[1-4] (?:fy)?\d{2,4}", re.I)


def looks_like_earnings_release(text: str) -> int:
    """Rough 0-3 score: mentions a quarter, has revenue, has financial tables."""
    score = 0
    if EARNINGS_MARKERS.search(text):
        score += 1
    if re.search(r"\b(?:revenue|net sales)\b", text, re.I):
        score += 1
    if text.count(" | ") > 40:
        score += 1
    return score


# ---------------------------------------------------------------------------
# Main fetch
# ---------------------------------------------------------------------------
@dataclass
class CompanyResult:
    ticker: str
    found: int = 0
    expected: int = config.QUARTERS_TO_FETCH
    problems: list[str] = field(default_factory=list)


def fetch_company(conn, client: SecClient, ticker: str, cik: int, today: date | None = None,
                  refresh_submissions: bool = False) -> CompanyResult:
    today = today or date.today()
    res = CompanyResult(ticker)
    since = today - timedelta(days=int(config.QUARTERS_TO_FETCH * 91.5) + 60)
    cands = earnings_8k_candidates(client, cik, since, refresh=refresh_submissions)

    fetched = []  # (row, exhibit, text, earnings_score)
    for r in cands:
        acc = r["accessionNumber"]
        idx_url = index_url(cik, acc)
        acc_et = parse_acceptance(r.get("acceptanceDateTime"))
        try:
            idx_html = client.get_text(idx_url)
        except Exception as exc:  # one bad filing must not stop the run
            res.problems.append(f"{acc}: index page failed ({exc})")
            _save_filing(conn, ticker, r, acc_et, None, idx_url, 0, "index_fetch_failed")
            continue
        idx_et = parse_index_accepted(idx_html)
        ranked = rank_exhibits(parse_index_documents(idx_html))
        if not ranked:
            _save_filing(conn, ticker, r, acc_et, idx_et, idx_url, 0, "exhibit_not_found")
            res.problems.append(f"{acc} ({r['filingDate']}): no EX-99 press release exhibit")
            continue
        best, text = None, ""
        for ex in ranked[:3]:  # try best-scored first, then fall back by content
            try:
                t = clean_html(client.get_text(ex.url))
            except Exception as exc:
                res.problems.append(f"{acc}: exhibit {ex.url} failed ({exc})")
                continue
            if looks_like_earnings_release(t) >= 2:
                best, text = ex, t
                break
            if best is None:
                best, text = ex, t
        fetched.append((r, acc_et, idx_et, idx_url, best, text, ranked))

    # Pick one earnings release per ~quarter: within a 45-day cluster keep the fullest release.
    fetched.sort(key=lambda f: f[0]["filingDate"], reverse=True)
    kept, skipped = [], []
    for f in fetched:
        fd = date.fromisoformat(f[0]["filingDate"])
        clash = next((k for k in kept if abs((date.fromisoformat(k[0]["filingDate"]) - fd).days) < CLUSTER_DAYS), None)
        if clash is None:
            kept.append(f)
            continue
        f_score = (looks_like_earnings_release(f[5]), len(f[5]))
        k_score = (looks_like_earnings_release(clash[5]), len(clash[5]))
        if f_score > k_score:
            kept[kept.index(clash)] = f
            skipped.append((clash, f[0]["accessionNumber"]))
        else:
            skipped.append((f, clash[0]["accessionNumber"]))

    kept = kept[: config.QUARTERS_TO_FETCH]
    kept_acc = {k[0]["accessionNumber"] for k in kept}
    for f, other in skipped:
        reason = f"likely not the quarterly release (kept {other} filed within {CLUSTER_DAYS} days)"
        _save_filing(conn, ticker, f[0], f[1], f[2], f[3], 0, reason)
        res.problems.append(f"{f[0]['accessionNumber']} ({f[0]['filingDate']}): skipped, {reason}")
    for f in fetched:
        if f in kept:
            continue
        if any(f is s[0] for s in skipped):
            continue
        _save_filing(conn, ticker, f[0], f[1], f[2], f[3], 0, "older than the 9-quarter window")

    for r, acc_et, idx_et, idx_url, ex, text, ranked in kept:
        acc = r["accessionNumber"]
        _save_filing(conn, ticker, r, acc_et, idx_et, idx_url, 1, None)
        flag = timing_flag(r.get("acceptanceDateTime"), idx_et)
        status = "fetched" if looks_like_earnings_release(text) >= 2 else "fetched_low_confidence"
        if status != "fetched":
            res.problems.append(f"{acc}: exhibit text does not look like a full earnings release")
        others = [e.url for e in ranked if e.url != ex.url]
        conn.execute(
            """INSERT INTO releases (release_id, accession, ticker, filing_date, acceptance_et,
                   exhibit_type, exhibit_description, exhibit_url, other_exhibits, text, text_chars,
                   status, timing_flag)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(release_id) DO UPDATE SET text=excluded.text, text_chars=excluded.text_chars,
                   status=excluded.status, acceptance_et=excluded.acceptance_et,
                   exhibit_url=excluded.exhibit_url, timing_flag=excluded.timing_flag""",
            (f"{ticker}_{acc}", acc, ticker, r["filingDate"],
             (idx_et or acc_et).isoformat() if (idx_et or acc_et) else None,
             ex.type, ex.description, ex.url, json.dumps(others), text, len(text), status, flag),
        )
        res.found += 1
    conn.commit()
    if res.found < res.expected:
        res.problems.append(f"only {res.found} of {res.expected} quarterly releases found")
    return res


def _save_filing(conn, ticker, r, acc_et, idx_et, idx_url, selected, reason):
    conn.execute(
        """INSERT OR REPLACE INTO filings (accession, ticker, form, filing_date, report_date,
               acceptance_raw, acceptance_et, acceptance_index_et, items, index_url, selected, skip_reason)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (r["accessionNumber"], ticker, r.get("form"), r.get("filingDate"), r.get("reportDate"),
         r.get("acceptanceDateTime"), acc_et and acc_et.isoformat(), idx_et and idx_et.isoformat(),
         r.get("items"), idx_url, selected, reason),
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pilot", action="store_true", help="only the 8 pilot companies")
    ap.add_argument("--tickers", nargs="*", help="specific tickers")
    ap.add_argument("--excerpts", type=int, default=0, help="print N cleaned release excerpts")
    ap.add_argument("--refresh", action="store_true", help="re-download submissions lists")
    args = ap.parse_args()

    client = SecClient()
    conn = db.connect()
    missing_cik = universe.save_companies(conn, client)
    cos = universe.companies(pilot_only=args.pilot)
    if args.tickers:
        cos = {t: c for t, c in cos.items() if t in args.tickers}

    total_found = total_expected = 0
    all_problems = []
    for t in cos:
        row = conn.execute("SELECT cik FROM companies WHERE ticker=?", (t,)).fetchone()
        if not row or not row["cik"]:
            all_problems.append(f"{t}: no CIK, skipped")
            total_expected += config.QUARTERS_TO_FETCH
            continue
        r = fetch_company(conn, client, t, row["cik"], refresh_submissions=args.refresh)
        total_found += r.found
        total_expected += r.expected
        print(f"{t:<5} {r.found}/{r.expected} releases")
        all_problems += [f"{t}: {p}" for p in r.problems]

    print(f"\nCoverage: {total_found} of {total_expected} found "
          f"({client.network_requests} SEC downloads, {client.cache_hits} from cache)")
    if missing_cik:
        print("No CIK:", ", ".join(missing_cik))
    if all_problems:
        print("\nIssues:")
        for p in all_problems:
            print("  -", p)

    if args.excerpts:
        rows = conn.execute(
            "SELECT ticker, filing_date, exhibit_type, text FROM releases ORDER BY RANDOM() LIMIT ?",
            (args.excerpts,)).fetchall()
        for row in rows:
            print(f"\n===== {row['ticker']} {row['filing_date']} {row['exhibit_type']} =====")
            print(row["text"][:2500])


if __name__ == "__main__":
    main()

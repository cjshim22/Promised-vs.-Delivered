"""Release finding and cleaning, with all network calls replaced by fixtures."""
import json
from datetime import date, datetime
from pathlib import Path

from src import db
from src.fetch_releases import (clean_html, earnings_8k_candidates, fetch_company, looks_like_earnings_release,
                                parse_acceptance, parse_index_accepted, parse_index_documents, rank_exhibits)

FIX = Path(__file__).parent / "fixtures"

RELEASE_HTML = """<html><body><p>NVIDIA Announces Financial Results for Second Quarter Fiscal 2026</p>
<p>Revenue of $46.7 billion, up 6% from Q1</p>
<table>""" + "".join(
    f"<tr><td>Revenue line {i}</td><td>$</td><td>1,{i:03d}</td><td></td><td>(</td><td>12</td><td>)</td><td>%</td></tr>"
    for i in range(50)) + "</table></body></html>"


def test_parse_acceptance_reads_eastern_clock_time():
    t = parse_acceptance("2025-08-27T16:21:05.000Z")
    assert (t.hour, t.minute) == (16, 21) and str(t.tzinfo) == "America/New_York"


def test_index_page_accepted_and_documents():
    html = (FIX / "index_nvda_like.htm").read_text()
    acc = parse_index_accepted(html)
    assert acc.strftime("%Y-%m-%d %H:%M:%S") == "2025-08-27 16:21:05"
    docs = parse_index_documents(html)
    assert docs[0].url.startswith("https://www.sec.gov/Archives/")  # /ix?doc= stripped
    ranked = rank_exhibits(docs)
    assert ranked[0].type == "EX-99.1"           # press release beats CFO commentary
    assert all(not d.url.endswith(".jpg") for d in ranked)


def test_clean_html_keeps_tables_readable():
    text = clean_html(RELEASE_HTML)
    assert "Second Quarter Fiscal 2026" in text
    assert "Revenue line 7 | $1,007 | (12)%" in text
    assert looks_like_earnings_release(text) == 3


class FakeClient:
    """Serves fixtures by URL; counts calls."""
    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def get_json(self, url, refresh=False):
        self.calls.append(url)
        return json.loads(self.pages[url])

    def get_text(self, url, refresh=False):
        self.calls.append(url)
        return self.pages[url]


def _submissions(rows):
    keys = ["accessionNumber", "filingDate", "reportDate", "acceptanceDateTime", "form", "items"]
    return json.dumps({"filings": {"recent": {k: [r[i] for r in rows] for i, k in enumerate(keys)}, "files": []}})


def test_fetch_company_picks_earnings_8ks_and_skips_preannouncement(tmp_path):
    cik = 1045810
    rows = [
        ("0001045810-25-000200", "2025-08-27", "2025-08-27", "2025-08-27T16:21:05.000Z", "8-K", "2.02,9.01"),
        ("0001045810-25-000150", "2025-08-05", "2025-08-05", "2025-08-05T08:00:00.000Z", "8-K", "2.02"),   # pre-announcement
        ("0001045810-25-000100", "2025-05-28", "2025-05-28", "2025-05-28T16:20:00.000Z", "8-K", "2.02,9.01"),
        ("0001045810-25-000090", "2025-05-01", "2025-05-01", "2025-05-01T16:00:00.000Z", "8-K", "5.02"),   # not earnings
        ("0001045810-25-000080", "2025-04-01", "2025-04-01", "2025-04-01T16:00:00.000Z", "10-Q", ""),
    ]
    idx = (FIX / "index_nvda_like.htm").read_text()
    pages = {"https://data.sec.gov/submissions/CIK0001045810.json": _submissions(rows)}
    for acc, *_ in rows:
        folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
        pages[f"{folder}/{acc}-index.htm"] = idx.replace("000104581025000200", acc.replace("-", ""))
        pages[f"{folder}/q2fy26pr.htm"] = RELEASE_HTML if acc != "0001045810-25-000150" else "<p>Preliminary update.</p>"
        pages[f"{folder}/q2fy26cfocommentary.htm"] = "<p>CFO commentary</p>"
    client = FakeClient(pages)
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO companies (ticker, sector, cik) VALUES ('NVDA','semiconductors',?)", (cik,))
    res = fetch_company(conn, client, "NVDA", cik, today=date(2025, 11, 30))
    assert res.found == 2
    kept = [r[0] for r in conn.execute("SELECT accession FROM releases ORDER BY accession")]
    assert kept == ["0001045810-25-000100", "0001045810-25-000200"]
    skip = conn.execute("SELECT skip_reason FROM filings WHERE accession='0001045810-25-000150'").fetchone()[0]
    assert "not the quarterly release" in skip
    assert any("only 2 of 9" in p for p in res.problems)  # coverage gap is reported, not hidden


def test_timestamp_disagreement_is_flagged(tmp_path):
    cik = 1
    rows = [("0000000001-25-000001", "2025-08-27", "2025-08-27", "2025-08-27T12:21:05.000Z", "8-K", "2.02")]
    acc = rows[0][0]
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{acc.replace('-', '')}"
    idx = (FIX / "index_nvda_like.htm").read_text().replace("/Archives/edgar/data/1045810/000104581025000200", folder.replace("https://www.sec.gov", ""))
    pages = {"https://data.sec.gov/submissions/CIK0000000001.json": _submissions(rows),
             f"{folder}/{acc}-index.htm": idx, f"{folder}/q2fy26pr.htm": RELEASE_HTML,
             f"{folder}/q2fy26cfocommentary.htm": "<p>x</p>"}
    conn = db.connect(tmp_path / "t.db")
    conn.execute("INSERT INTO companies (ticker, sector, cik) VALUES ('X','semiconductors',1)")
    fetch_company(conn, FakeClient(pages), "X", cik, today=date(2025, 11, 30))
    flag = conn.execute("SELECT timing_flag FROM releases").fetchone()[0]
    assert flag and flag.startswith("timing_unclear")


def test_candidates_filter_by_item_and_date():
    rows = [("a", "2025-08-27", "", "2025-08-27T16:00:00.000Z", "8-K", "2.02"),
            ("b", "2022-01-01", "", "2022-01-01T16:00:00.000Z", "8-K", "2.02"),
            ("c", "2025-07-01", "", "2025-07-01T16:00:00.000Z", "8-K/A", "2.02,9.01"),
            ("d", "2025-07-02", "", "2025-07-02T16:00:00.000Z", "8-K", "7.01")]
    client = FakeClient({"https://data.sec.gov/submissions/CIK0000000005.json": _submissions(rows)})
    got = [r["accessionNumber"] for r in earnings_8k_candidates(client, 5, date(2023, 6, 1))]
    assert got == ["a", "c"]


def test_timing_flag_accepts_utc_or_eastern_reading():
    from src.fetch_releases import ET, timing_flag

    idx = datetime(2026, 11, 17, 16, 20, 51, tzinfo=ET)
    assert timing_flag("2026-11-17T21:20:51.000Z", idx) is None      # Z = UTC (EST, +5h)
    assert timing_flag("2026-11-17T16:20:51.000Z", idx) is None      # Eastern clock time
    assert timing_flag("2026-11-17T13:00:00.000Z", idx).startswith("timing_unclear")
    assert timing_flag(None, None).startswith("timing_unclear")

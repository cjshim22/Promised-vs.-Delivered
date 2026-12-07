"""Leadership-change module (EXPLORATORY: every result is a case study, the sample is small).

Steps (pilot first, as Chris asked on 2026-11-30):
  python -m src.leadership fetch                 # free: find 8-K Item 5.02 filings, save their text
  python -m src.leadership classify --estimate   # free: show the Claude cost estimate
  python -m src.leadership classify              # paid: Claude classifies each top-officer change
  python -m src.leadership report                # free: timelines + before/after case studies

Chris's scope rules (2026-11-30):
- Top officers only. CEO and CFO are PRIMARY (they set and present guidance); COO and president
  are kept but labeled SECONDARY so they don't water down the case studies.
- A CEO who is also president is one change, not two.
- Board seats and pay plans (also filed under Item 5.02) don't count.

Design choices (one sentence each):
- A cheap keyword check skips filings that never name a top-officer title, so Claude is only paid
  to read filings that could contain a change (the skipped ones are listed, not hidden).
- The announcement-day reaction uses the TOTAL move (last close before the filing to the close
  after), because these filings often land during market hours, when a "tradeable" start would
  miss the news; filings on the same day as an earnings release are flagged as confounded.
- "Before vs. after" uses only guidance and tone from releases fully on one side of the change,
  so nothing after the change leaks into the "before" side.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, timedelta

import config
from src import budget, db, universe
from src.extract import add_outcome, add_spend, finish_run, start_run
from src.fetch_releases import (
    _rows_from_block, clean_html, index_url, looks_like_earnings_release, parse_acceptance,
    parse_index_documents,
)

LEADERSHIP_ITEM = "5.02"
PROMPT_VERSION = "leadership_v1"
EST_OUTPUT_TOKENS = 1200          # per filing, pessimistic (thinking counts as output)
PRIMARY_ROLES = {"ceo", "cfo"}
OFFICER_WORDS = re.compile(
    r"chief executive officer|chief financial officer|chief operating officer|"
    r"principal executive officer|principal financial officer|(?<!vice )\bpresident\b", re.I)

SCHEMA = {
    "type": "object",
    "properties": {
        "changes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "person": {"type": "string"},
                    "roles": {"type": "array", "items": {"type": "string", "enum": ["ceo", "cfo", "coo", "president"]}},
                    "change": {"type": "string", "enum": ["departure", "appointment", "role_change"]},
                    "interim": {"type": "string", "enum": ["interim", "permanent", "unclear"]},
                    "origin": {"type": "string", "enum": ["internal", "external", "unclear", "not_applicable"]},
                    "timing": {"type": "string", "enum": ["sudden", "planned", "unclear"]},
                    "effective_date": {"type": ["string", "null"]},
                    "reason_stated": {"type": ["string", "null"]},
                    "evidence": {"type": "string"},
                },
                "required": ["person", "roles", "change", "interim", "origin", "timing",
                             "effective_date", "reason_stated", "evidence"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["changes"],
    "additionalProperties": False,
}


# ---------------------------------------------------------------------------
# Fetch (free)
# ---------------------------------------------------------------------------
def item_502_filings(client, cik: int, since: date) -> list[dict]:
    sub = client.get_json(config.SEC_SUBMISSIONS_URL.format(cik=cik))
    rows = _rows_from_block(sub["filings"]["recent"])
    if min((r["filingDate"] for r in rows), default="9999") > since.isoformat():
        for extra in sub["filings"].get("files", []):
            if extra.get("filingTo", "") >= since.isoformat():
                rows += _rows_from_block(client.get_json(f"https://data.sec.gov/submissions/{extra['name']}"))
    return [r for r in rows if r.get("form") in ("8-K", "8-K/A")
            and LEADERSHIP_ITEM in [i.strip() for i in (r.get("items") or "").split(",")]
            and r["filingDate"] >= since.isoformat()]


def item_section(text: str, item: str = LEADERSHIP_ITEM) -> str:
    """The text of one 8-K item, from its heading to the next item heading or the signatures."""
    # Some filings open with a table of contents that repeats the heading, so take every
    # occurrence and keep the longest section (the real one).
    best = ""
    for m in re.finditer(rf"item\s*{re.escape(item)}\b", text, re.I):
        rest = text[m.start():]
        end = re.search(r"\n\s*(item\s*\d\.\d\d\b|signatures?\b)", rest[10:], re.I)
        sec = (rest[: end.start() + 10] if end else rest).strip()
        if len(sec) > len(best):
            best = sec
    return best


def fetch(conn, client, tickers: list[str], today: date | None = None) -> list[str]:
    today = today or date.today()
    since = today - timedelta(days=int(config.QUARTERS_TO_FETCH * 91.5) + 60)  # same window as releases
    problems = []
    for t in tickers:
        cik = conn.execute("SELECT cik FROM companies WHERE ticker=?", (t,)).fetchone()["cik"]
        for r in item_502_filings(client, cik, since):
            acc = r["accessionNumber"]
            if conn.execute("SELECT 1 FROM leadership_filings WHERE accession=? AND status!='fetch_failed'",
                            (acc,)).fetchone():
                continue
            url = index_url(cik, acc)
            acc_et = parse_acceptance(r.get("acceptanceDateTime"))
            try:
                docs = parse_index_documents(client.get_text(url))
                main = next((d for d in docs if d.type in ("8-K", "8-K/A")), None)
                body = item_section(clean_html(client.get_text(main.url))) if main else ""
                extra = []
                for d in docs:
                    if d.type.startswith("EX-99") and re.search(r"\.(htm|html|txt)$", d.url, re.I):
                        t_ex = clean_html(client.get_text(d.url))
                        if looks_like_earnings_release(t_ex) < 2:  # skip earnings releases
                            extra.append(t_ex)
                text = body + ("\n\n<attached press release>\n" + "\n\n".join(extra) if extra else "")
                status = "fetched"
            except Exception as exc:  # one bad filing must not stop the run
                text, status = "", "fetch_failed"
                problems.append(f"{t} {acc}: {exc}")
            conn.execute(
                "INSERT OR REPLACE INTO leadership_filings (accession, ticker, filing_date, acceptance_et, "
                "items, index_url, text, officer_mention, status) VALUES (?,?,?,?,?,?,?,?,?)",
                (acc, t, r["filingDate"], acc_et.isoformat() if acc_et else None, r.get("items"), url,
                 text, int(bool(OFFICER_WORDS.search(text))), status))
            conn.commit()
    return problems


# ---------------------------------------------------------------------------
# Classify (paid)
# ---------------------------------------------------------------------------
def load_prompt() -> str:
    return (config.PROMPTS_DIR / f"{PROMPT_VERSION}.md").read_text()


def build_params(model: str, ticker: str, text: str, prompt: str) -> dict:
    return {
        "model": model,
        "max_tokens": config.MAX_OUTPUT_TOKENS,
        "system": prompt,
        "messages": [{"role": "user", "content": f"Ticker: {ticker}\n\n<filing>\n{text}\n</filing>"}],
        "output_config": {"effort": config.EXTRACTION_EFFORT,
                          "format": {"type": "json_schema", "schema": SCHEMA}},
    }


def parse(msg) -> tuple[dict | None, str | None]:
    if getattr(msg, "stop_reason", None) in ("refusal", "max_tokens"):
        return None, msg.stop_reason
    text = next((b.text for b in msg.content if getattr(b, "type", None) == "text"), None)
    try:
        data = json.loads(text or "")
    except json.JSONDecodeError as exc:
        return None, f"bad JSON: {exc}"
    for c in data.get("changes", []):
        if not c["roles"]:
            return None, f"change for {c['person']} has no top-officer role"
    return data, None


def tier(roles: list[str]) -> str:
    return "primary" if PRIMARY_ROLES & set(roles) else "secondary"


def save_changes(conn, accession: str, ticker: str, data: dict) -> None:
    conn.execute("DELETE FROM leadership_changes WHERE accession=?", (accession,))
    merged: dict[tuple, dict] = {}
    for c in data.get("changes", []):
        key = (c["person"].strip().lower(), c["change"])  # same person + same change = one change
        if key in merged:
            merged[key]["roles"] = sorted(set(merged[key]["roles"]) | set(c["roles"]))
        else:
            merged[key] = dict(c, roles=sorted(set(c["roles"])))
    for i, c in enumerate(merged.values()):
        conn.execute(
            "INSERT INTO leadership_changes VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (accession, i, ticker, c["person"], ",".join(c["roles"]), tier(c["roles"]), c["change"],
             c["interim"], c["origin"], c["timing"], c["effective_date"], c["reason_stated"], c["evidence"]))


def pending(conn) -> list:
    return conn.execute("SELECT * FROM leadership_filings WHERE status IN ('fetched','classify_failed') "
                        "AND officer_mention=1 ORDER BY ticker, acceptance_et").fetchall()


def estimate(conn, model: str) -> tuple[int, float]:
    rows = pending(conn)
    prompt_chars = len(load_prompt())
    tin = sum((len(r["text"]) + prompt_chars) / config.CHARS_PER_TOKEN_ESTIMATE for r in rows)
    return len(rows), budget.cost_usd(model, int(tin), EST_OUTPUT_TOKENS * len(rows))


def classify(conn, client, model: str) -> int:
    n, est = estimate(conn, model)
    budget.check(conn, est)
    run_id = start_run(conn, f"leadership classify n={n} model={model} prompt={PROMPT_VERSION}", n)
    conn.execute("UPDATE runs SET phase='leadership' WHERE run_id=?", (run_id,))
    prompt = load_prompt()
    status = "done"
    for r in pending(conn):
        if budget.spent(conn) >= config.BUDGET_CAP_USD:
            status = "stopped_at_budget_cap"
            break
        data, error, cost = None, "not attempted", 0.0
        for _ in range(1 + config.EXTRACT_RETRIES_ON_BAD_JSON):
            try:
                msg = client.messages.create(**build_params(model, r["ticker"], r["text"], prompt))
            except Exception as exc:
                error = f"API error: {type(exc).__name__}: {exc}"
                continue
            tin, tout, c = budget.usage_cost(model, msg.usage)
            add_spend(conn, run_id, tin, tout, c)
            cost += c
            data, error = parse(msg)
            if data:
                break
        add_outcome(conn, run_id, bool(data))
        conn.execute("UPDATE leadership_filings SET status=?, json=?, model=?, prompt_version=?, cost_usd=? "
                     "WHERE accession=?",
                     ("classified" if data else "classify_failed", json.dumps(data or {"error": error}),
                      model, PROMPT_VERSION, cost, r["accession"]))
        if data:
            save_changes(conn, r["accession"], r["ticker"], data)
        conn.commit()
        print(f"  {r['ticker']} {r['filing_date']}: "
              + (f"{len(data['changes'])} change(s)" if data else f"FAILED ({error})"))
    conn.execute("UPDATE leadership_filings SET status='skipped_no_officer' "
                 "WHERE status='fetched' AND officer_mention=0")
    finish_run(conn, run_id, status)
    return run_id


# ---------------------------------------------------------------------------
# Case studies (free)
# ---------------------------------------------------------------------------
def events(conn, tickers: list[str]) -> list[dict]:
    """One event per filing with at least one change; tier = primary if any CEO/CFO change.

    An 8-K/A or a second filing often repeats a change already reported: the same person, change
    and interim status within a year counts once (the first filing; companies often
    file again when an announced change takes effect)."""
    out, seen = [], {}
    for f in conn.execute(
            f"SELECT * FROM leadership_filings WHERE status='classified' AND ticker IN "
            f"({','.join('?' * len(tickers))}) ORDER BY ticker, acceptance_et", tickers):
        ch = [dict(c) for c in conn.execute("SELECT * FROM leadership_changes WHERE accession=? ORDER BY seq",
                                            (f["accession"],))]
        day = date.fromisoformat(f["filing_date"])
        fresh = []
        for c in ch:
            key = (f["ticker"], c["person"].strip().lower(), c["change"], c["interim"])
            if key in seen and (day - seen[key]).days <= 365:
                continue
            seen[key] = day
            fresh.append(c)
        ch = fresh
        if not ch:
            continue
        out.append({"accession": f["accession"], "ticker": f["ticker"], "acceptance_et": f["acceptance_et"],
                    "filing_date": f["filing_date"], "items": f["items"], "changes": ch,
                    "tier": "primary" if any(c["tier"] == "primary" for c in ch) else "secondary"})
    return out


def announcement_reaction(conn, ev: dict, px: dict, bench) -> dict:
    """Total excess return vs SMH, day 0 and day 1, from the last close before the filing."""
    from src.reactions import excess, window_returns
    from src.timing import classify as classify_time

    t = classify_time(ev["acceptance_et"])
    if ev["ticker"] not in px or t.day0 is None:
        return {"session": t.session, "d0": None, "d1": None, "confounded": None}
    ex = excess(window_returns(px[ev["ticker"]], t, horizons=[0, 1]), window_returns(bench, t, horizons=[0, 1]))
    same_day_release = conn.execute(
        "SELECT release_id FROM releases WHERE ticker=? AND day0=?", (ev["ticker"], t.day0.isoformat())).fetchone()
    return {"session": t.session, "day0": t.day0.isoformat(), "d0": ex[("total", 0)], "d1": ex[("total", 1)],
            "confounded": bool(same_day_release) or "2.02" in (ev["items"] or "")}


def before_after(rt, ev: dict, k: int = 4) -> dict:
    """Up to k releases on each side of the change, for this company only.

    Guides: a guide counts for the side on which it was PUBLISHED (management that set it).
    Its outcome is known only when the next release comes out, which may be after the change;
    that is fine, because the question is how guidance set by each team turned out.
    """
    d = rt[rt.ticker == ev["ticker"]].sort_values("acceptance_et")
    cut = ev["acceptance_et"]
    pre, post = d[d.acceptance_et < cut].tail(k), d[d.acceptance_et > cut].head(k)

    def side(x):
        outs = x["guide_outcome_next"].dropna()
        return {"n_releases": len(x),
                "guides_scored": len(outs), "beat": int((outs == "beat").sum()),
                "met": int((outs == "met").sum()), "missed": int((outs == "missed").sum()),
                "tone": x.tone.value_counts().to_dict()}
    return {"before": side(pre), "after": side(post)}


def release_frame(conn, tickers):
    """Release table plus, for each release, the outcome of the revenue guide IT published."""
    from src import credibility

    rt = credibility.release_table(conn, pilot_only=False)
    rt = rt[rt.ticker.isin(tickers)].copy()
    out = {r["release_id"]: r["outcome"] for r in conn.execute(
        "SELECT g.release_id, c.outcome FROM credibility c JOIN guidance_items g USING(item_id) "
        "WHERE g.metric='revenue' AND c.outcome IN ('beat','met','missed')")}
    rt["guide_outcome_next"] = rt.release_id.map(out)
    return rt


def _pct(x):
    return "n/a" if x is None else f"{x * 100:+.1f}%"


def report(conn, tickers: list[str]) -> str:
    from src.prices import get_prices
    from src.timing import last_completed_session

    evs = events(conn, tickers)
    rt = release_frame(conn, tickers)
    end = last_completed_session()
    start = date.fromisoformat(min(e["filing_date"] for e in evs)) - timedelta(days=10) if evs else end
    main_bench, _ = universe.benchmarks()
    bench = get_prices(main_bench, start, end)
    px = {t: get_prices(t, start, end) for t in {e["ticker"] for e in evs}}

    n_f = conn.execute(f"SELECT status, COUNT(*) n FROM leadership_filings WHERE ticker IN "
                       f"({','.join('?' * len(tickers))}) GROUP BY status", tickers).fetchall()
    scope = "all 25 companies" if len(tickers) >= 25 else f"{len(tickers)} companies"
    L = [f"# Leadership changes: case studies ({scope})", "",
         "**EXPLORATORY. Every result below is a case study, not a statistical finding: the sample is",
         "small and each change has its own story.** Research tool, not investment advice.", "",
         "Scope (Chris, 2026-11-30): top officers only. **Primary** = CEO or CFO changes (they set and",
         "present guidance). **Secondary** = COO or president only. A CEO who is also president is one",
         "change. Board seats and pay plans are excluded. Beat/met/missed is vs. the company's own",
         "prior guidance (no consensus data).", "",
         "Item 5.02 filings found: " + ", ".join(f"{r['status']} {r['n']}" for r in n_f) + ".",
         "(skipped_no_officer = filing names no top-officer title, e.g. board seats or pay plans; not sent to Claude.)", ""]
    for tier_name in ("primary", "secondary"):
        sel = [e for e in evs if e["tier"] == tier_name]
        L += [f"## {tier_name.capitalize()} changes ({len(sel)} filings)", ""]
        if tier_name == "secondary":
            L += ["Note: some \"president\" entries may be division presidents rather than the company",
                  "president (e.g. Teradyne's Ujjwal Kumar, Marvell's Raghib Hussain);",
                  "check the filing before treating one as a company-level change.", ""]
        if not sel:
            L += ["None in the pilot window.", ""]
            continue
        L += ["| Company | Filed | Who | Change | Roles | Interim? | Origin | Sudden/planned | Day-0 / day-1 total vs SMH |",
              "|---|---|---|---|---|---|---|---|---|"]
        for e in sel:
            r = announcement_reaction(conn, e, px, bench)
            react = f"{_pct(r['d0'])} / {_pct(r['d1'])}" + (" (same day as earnings: confounded)" if r.get("confounded") else "")
            for i, c in enumerate(e["changes"]):
                L.append(f"| {e['ticker'] if i == 0 else ''} | {e['filing_date'] if i == 0 else ''} | {c['person']} | "
                         f"{c['change']} | {c['roles'].upper().replace(',', '+')} | {c['interim']} | {c['origin']} | "
                         f"{c['timing']} | {react if i == 0 else ''} |")
        L += [""]
        if tier_name == "primary":
            L += ["### Before vs. after each primary change (same company, up to 4 releases each side)", "",
                  "Guides = next-quarter revenue guides published by that side's management, and how they turned out.", "",
                  "| Company | Filed | Change | Before: guides beat/met/missed | After: guides beat/met/missed | Tone before | Tone after |",
                  "|---|---|---|---|---|---|---|"]
            for e in sel:
                ba = before_after(rt, e)
                b, a = ba["before"], ba["after"]
                what = "; ".join(f"{c['roles'].upper().replace(',', '+')} {c['change']}" for c in e["changes"]
                                 if c["tier"] == "primary")
                fmt = lambda s: f"{s['beat']}/{s['met']}/{s['missed']} (of {s['guides_scored']})" if s["guides_scored"] else "none yet"
                tone = lambda s: ", ".join(f"{k} {v}" for k, v in s["tone"].items()) or "none"
                L.append(f"| {e['ticker']} | {e['filing_date']} | {what} | {fmt(b)} | {fmt(a)} | {tone(b)} | {tone(a)} |")
            L += ["", "Read with care: with at most 4 guides a side, one quarter changes the picture, and the",
                  "industry cycle moves every company at once. Compare against the same company's peers.", ""]
    L += ["## Timelines", "", "Each company's releases in order, with leadership changes marked (▲ primary, △ secondary).", ""]
    for t in tickers:
        items = [(r.acceptance_et, f"{r.acceptance_et[:10]} earnings ({r.fiscal_period}): revenue vs prior guide "
                  f"{r.rev_outcome if isinstance(r.rev_outcome, str) else 'n/a (first release)'}, tone {r.tone}") for r in rt[rt.ticker == t].itertuples()]
        for e in evs:
            if e["ticker"] == t:
                who = "; ".join(f"{c['person']} {c['change']} {c['roles'].upper().replace(',', '+')}"
                                f" ({c['interim']}, {c['timing']})" for c in e["changes"])
                items.append((e["acceptance_et"], f"{'▲' if e['tier'] == 'primary' else '△'} {e['filing_date']} {who}"))
        L += [f"**{t}**", ""] + [f"- {s}" for _, s in sorted(items)] + [""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["fetch", "classify", "report"])
    ap.add_argument("--all", action="store_true", help="all companies (default: the 8 pilot companies)")
    ap.add_argument("--estimate", action="store_true", help="classify: show the cost estimate only")
    args = ap.parse_args()
    conn = db.connect()
    tickers = list(universe.companies(pilot_only=not args.all))
    model = config.EXTRACTION_MODEL
    if args.step == "fetch":
        from src.sec_client import SecClient
        client = SecClient()
        problems = fetch(conn, client, tickers)
        for r in conn.execute("SELECT ticker, COUNT(*) n, SUM(officer_mention) o FROM leadership_filings "
                              "GROUP BY ticker ORDER BY ticker"):
            print(f"{r['ticker']:<5} {r['n']} Item 5.02 filings, {r['o']} name a top-officer title")
        print(f"({client.network_requests} SEC downloads, {client.cache_hits} from cache)")
        for p in problems:
            print("WARNING:", p)
    elif args.step == "classify":
        n, est = estimate(conn, model)
        print(f"{n} filings to classify with {model}, prompt {PROMPT_VERSION}. Estimated cost (pessimistic): ${est:.2f}")
        print(budget.report(conn))
        if args.estimate or not n:
            return
        from src.extract import make_client
        run_id = classify(conn, make_client(), model)
        conn = db.connect()
        r = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        print(f"\nRun {run_id}: {r['n_ok']} ok, {r['n_failed']} failed, cost ${r['cost_usd']:.4f}")
        print(budget.report(conn))
    else:
        text = report(conn, tickers)
        out = config.ROOT / "docs" / ("LEADERSHIP_CASE_STUDIES.md" if args.all else "LEADERSHIP_PILOT_CASE_STUDIES.md")
        out.write_text(text)
        print(text)
        print(f"\nWrote {out}")


if __name__ == "__main__":
    main()

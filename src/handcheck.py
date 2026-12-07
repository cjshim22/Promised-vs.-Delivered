"""Phase 6a: hand-check of Claude's extractions by a person.

Steps:
  python -m src.handcheck draw     -> picks 30 releases, writes data/review/handcheck_items.json
                                      (each item: Claude's value + the passage it came from)
  python -m src.handcheck score F  -> reads the answers file F (JSON exported from the checking page),
                                      fills the `handcheck` table, writes docs/PHASE6_HANDCHECK.md

Design choices (each one sentence, for interviews):
- Sample: 30 releases, an equal share from every one of the 25 companies (seed 42), leaving out the
  Phase 3 sample so the check is independent of the data used to pick the model.
- Six fields per release: fiscal quarter, revenue, GAAP gross margin, GAAP diluted EPS, next-quarter
  revenue guide, and tone; these are the fields the main questions depend on.
- The checker sees the passage of the release that holds the value, so a yes/no takes seconds;
  when the number can't be found written out, the page says so and links the full release.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
from collections import defaultdict

import config
from src import db

ITEMS_JSON = config.REVIEW_DIR / "handcheck_items.json"
SAMPLE_CSV = config.REVIEW_DIR / "handcheck_sample.csv"

FIELDS = ("fiscal_period", "revenue", "gross_margin_gaap", "eps_gaap", "revenue_guide", "tone")
LABELS = {"fiscal_period": "Fiscal quarter", "revenue": "Revenue", "gross_margin_gaap": "Gross margin (GAAP)",
          "eps_gaap": "Diluted EPS (GAAP)", "revenue_guide": "Next-quarter revenue guide", "tone": "Tone"}
WINDOW = 220


def draw(conn, n: int = config.HANDCHECK_SAMPLE_SIZE, seed: int = config.RANDOM_SEED) -> list[str]:
    exclude = set()
    p3 = config.REVIEW_DIR / "phase3_sample.csv"
    if p3.exists():
        exclude = {r["release_id"] for r in csv.DictReader(open(p3))}
    rng = random.Random(seed)
    by_co = defaultdict(list)
    for r in conn.execute("SELECT r.release_id, r.ticker FROM releases r JOIN extractions e USING(release_id) "
                          "WHERE e.model=? AND e.prompt_version=? AND e.status='ok' AND r.text IS NOT NULL "
                          "ORDER BY r.release_id", (config.EXTRACTION_MODEL, config.PROMPT_VERSION)):
        if r["release_id"] not in exclude:
            by_co[r["ticker"]].append(r["release_id"])
    cos = sorted(by_co)
    per, extra = divmod(n, len(cos))
    extras = set(rng.sample(cos, extra))
    picked = []
    for t in cos:
        picked += rng.sample(by_co[t], min(len(by_co[t]), per + (t in extras)))
    rng.shuffle(picked)  # mixed order so each batch has several companies
    return picked


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def _num_variants(value: float, unit: str) -> list[str]:
    v = float(value)
    out = []
    if unit == "usd_millions":
        out += [f"{v:,.0f}", f"{v:,.1f}", f"{v:.0f}", f"{v:.1f}"]
        b = v / 1000
        out += [f"{b:.2f} billion", f"{b:.1f} billion", f"{b:.3f} billion"]
    elif unit == "percent":
        out += [f"{v:.1f}%", f"{v:.1f} %", f"{v:.1f} percent", f"{v:.2f}%", f"{v:.0f}%", f"{v:.1f}"]
    else:  # per share
        out += [f"{v:.2f}", f"({abs(v):.2f})"]
    return [x for i, x in enumerate(out) if x not in out[:i]]


def find_passage(text: str, needles: list[str]) -> tuple[str | None, str | None]:
    """First place one of the needles appears (as a whole number token). Returns (passage, match)."""
    t = _clean(text)
    for nd in needles:
        for m in re.finditer(re.escape(nd), t, flags=re.I):
            before = t[m.start() - 1] if m.start() else " "
            after = t[m.end()] if m.end() < len(t) else " "
            if before.isdigit() or (after.isdigit()) or (after == "." and m.end() + 1 < len(t)
                                                          and t[m.end() + 1].isdigit()):
                continue
            end = m.end()  # highlight the whole number ("180" inside "180,189")
            while end < len(t) and (t[end].isdigit() or (t[end] in ",." and end + 1 < len(t)
                                                          and t[end + 1].isdigit())):
                end += 1
            a, b = max(0, m.start() - WINDOW), min(len(t), end + WINDOW)
            return ("…" if a else "") + t[a:b] + ("…" if b < len(t) else ""), t[m.start():end]
    return None, None


FALLBACK = {
    "revenue": [r"total (net )?revenue", r"revenue"],
    "gross_margin_gaap": [r"gross margin", r"gross profit"],
    "eps_gaap": [r"diluted", r"per share"],
    "revenue_guide": [r"outlook", r"guidance", r"expects?", r"anticipates?"],
    "tone": [r"\bCEO\b", r"said"],
}


def find_keyword(text: str, patterns: list[str]) -> tuple[str | None, str | None]:
    t = _clean(text)
    for pat in patterns:
        m = re.search(pat, t, re.I)
        if m:
            a, b = max(0, m.start() - 120), min(len(t), m.end() + 2 * WINDOW)
            return ("…" if a else "") + t[a:b] + ("…" if b < len(t) else ""), t[m.start():m.end()]
    return None, None


def _period_passage(text: str) -> tuple[str | None, str | None]:
    t = _clean(text)[:4000]
    m = re.search(r"(first|second|third|fourth|1st|2nd|3rd|4th|Q[1-4])[^.]{0,40}?(quarter|fiscal)", t, re.I)
    if not m:
        return t[:400] + "…", None
    a, b = max(0, m.start() - 150), min(len(t), m.end() + 250)
    return ("…" if a else "") + t[a:b] + "…", t[m.start():m.end()]


def fmt_value(field: str, v, unit: str | None = None) -> str:
    if v is None:
        return "not given"
    if field == "revenue":
        return f"${v:,.0f} million"
    if field == "gross_margin_gaap":
        return f"{v}%"
    if field == "eps_gaap":
        return f"${v:.2f}" if v >= 0 else f"-${abs(v):.2f}"
    return str(v)


def build_items(conn, rids: list[str]) -> list[dict]:
    rel = {r["release_id"]: dict(r) for r in conn.execute(
        "SELECT release_id, ticker, filing_date, exhibit_url, text FROM releases")}
    ext = {r["release_id"]: json.loads(r["json"]) for r in conn.execute(
        "SELECT release_id, json FROM extractions WHERE model=? AND prompt_version=? AND status='ok'",
        (config.EXTRACTION_MODEL, config.PROMPT_VERSION))}
    out = []
    for i, rid in enumerate(rids, 1):
        r, d = rel[rid], ext[rid]
        text = r["text"] or ""
        acts = {(a["metric"], a["basis"]): a for a in d.get("actuals", [])}
        items = []

        p, m = _period_passage(text)
        items.append({"field": "fiscal_period", "claude": d.get("fiscal_period") or "not given",
                      "passage": p, "match": m,
                      "hint": "Is this the quarter the release reports on? (Fiscal year can differ from calendar year.)"})

        rev = next((a for k, a in acts.items() if k[0] == "revenue"), None)
        gm = acts.get(("gross_margin", "gaap"))
        eps = acts.get(("eps_diluted", "gaap"))
        for field, a, hint in (("revenue", rev, "Total revenue for the quarter."),
                               ("gross_margin_gaap", gm, "GAAP (not adjusted) gross margin for the quarter."),
                               ("eps_gaap", eps, "GAAP (not adjusted) diluted earnings per share for the quarter.")):
            if a is None or a.get("value") is None:
                items.append({"field": field, "claude": "not given", "passage": None, "match": None,
                              "hint": hint + " Claude found none. Answer Yes if the release doesn't state it."})
                continue
            p, m = find_passage(text, _num_variants(a["value"], a["unit"]))
            items.append({"field": field, "claude": fmt_value(field, a["value"]), "passage": p,
                          "match": m, "hint": hint})

        g = next((g for g in d.get("guidance_items", []) if g["metric"] == "revenue"
                  and (g["period"].lower() == "next quarter" or re.match(r"FY\d{4} Q[1-4]$", g["period"]))), None)
        if g:
            rng = (f"${g['low']:,.0f}–${g['high']:,.0f} million" if g["low"] != g["high"]
                   else f"about ${g['low']:,.0f} million")
            needle = [g.get("as_stated", "")[:60]] + _num_variants(g["low"], g["unit"])
            p, m = find_passage(text, [x for x in needle if x])
            items.append({"field": "revenue_guide", "claude": f"{rng} for {g['period']}",
                          "quote": g.get("as_stated"), "passage": p, "match": m,
                          "hint": "Revenue the company expects next quarter (low to high)."})
        else:
            items.append({"field": "revenue_guide", "claude": "no next-quarter revenue guide", "passage": None,
                          "match": None, "hint": "Claude found no revenue outlook for next quarter. Answer Yes if the release gives none."})

        ev = d.get("tone_evidence") or ""
        p, m = find_passage(text, [ev[:50]]) if ev else (None, None)
        items.append({"field": "tone", "claude": d.get("tone") or "not given", "quote": ev, "passage": p,
                      "match": m, "hint": "Would you describe management's tone this way "
                                          "(confident / neutral / cautious)? Based on the quote."})

        for it in items:
            if not it["passage"] and it["field"] in FALLBACK:
                fp, fm = find_keyword(text, FALLBACK[it["field"]])
                if fp:
                    it["passage"], it["match"] = fp, fm
                    it["nearest"] = True  # exact number not found: closest relevant passage instead
        for it in items:
            it["id"] = f"r{i:02d}-{it['field']}"
            it["label"] = LABELS[it["field"]]
        out.append({"n": i, "release_id": rid, "ticker": r["ticker"], "filing_date": r["filing_date"],
                    "url": r["exhibit_url"], "items": items})
    return out


def write_draw(conn) -> list[dict]:
    rids = draw(conn)
    data = build_items(conn, rids)
    config.REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    ITEMS_JSON.write_text(json.dumps(data, indent=1))
    with open(SAMPLE_CSV, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["order", "release_id", "ticker"])
        for x in data:
            w.writerow([x["n"], x["release_id"], x["ticker"]])
    return data


def score(conn, answers: dict[str, dict], data: list[dict]) -> dict[str, dict]:
    """answers: item id -> {"answer": "yes"|"no"|"unsure", "fix": str}. Fills `handcheck`."""
    per = {f: {"yes": 0, "no": 0, "unsure": 0, "blank": 0} for f in FIELDS}
    for rel in data:
        for it in rel["items"]:
            a = answers.get(it["id"], {})
            ans = a.get("answer") or "blank"
            per[it["field"]][ans] = per[it["field"]].get(ans, 0) + 1
            conn.execute("INSERT OR REPLACE INTO handcheck (release_id, field, claude_value, human_value, agree) "
                         "VALUES (?,?,?,?,?)", (rel["release_id"], it["field"], it["claude"],
                                                a.get("fix") or (it["claude"] if ans == "yes" else None),
                                                {"yes": 1, "no": 0}.get(ans)))
    conn.commit()
    return per


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("draw")
    s = sub.add_parser("score")
    s.add_argument("answers_json")
    args = ap.parse_args()
    conn = db.connect()
    if args.cmd == "draw":
        data = write_draw(conn)
        found = sum(1 for x in data for it in x["items"] if it["passage"])
        total = sum(len(x["items"]) for x in data)
        print(f"Drew {len(data)} releases from {len({x['ticker'] for x in data})} companies; "
              f"{total} items, passage found for {found}. Wrote {ITEMS_JSON}.")
    else:
        data = json.loads(ITEMS_JSON.read_text())
        per = score(conn, json.load(open(args.answers_json)), data)
        for f, c in per.items():
            n = c["yes"] + c["no"]
            acc = f"{c['yes'] / n:.0%}" if n else "n/a"
            print(f"{LABELS[f]:<28} right {c['yes']:>2} / {n:<2} ({acc}), unsure {c['unsure']}, blank {c['blank']}")


if __name__ == "__main__":
    main()

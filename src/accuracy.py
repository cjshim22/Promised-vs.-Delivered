"""Accuracy checks for Claude's extractions.

Phase 3 (model comparison):
  python -m src.accuracy sample                      # draw the 30-release sample (stratified, seed 42)
  python -m src.accuracy compare A B                 # side-by-side of two models -> data/review/model_comparison.csv
  python -m src.accuracy score A B                   # after the reference column is filled in

How the reference is built (and why): wherever the two models give the same answer, that answer
is taken as the reference unless a spot check says otherwise (two different models making the
identical mistake is rare). Every disagreement is settled by reading the release itself, and the
`reference` column records that answer with a short note. This puts reading effort where it
matters. 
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

COMPARE_CSV = config.REVIEW_DIR / "model_comparison.csv"
NUMERIC_TOL_REL = 0.005   # numbers within 0.5% count as the same (rounding differences)
NUMERIC_TOL_ABS = 0.011   # ...or within 0.011 (EPS cents, margin tenths)


def draw_sample(conn, n: int = config.HANDCHECK_SAMPLE_SIZE, seed: int = config.RANDOM_SEED,
                name: str = "phase3") -> list[str]:
    """Stratified: an equal share from each pilot company, random within company."""
    rng = random.Random(seed)
    by_co = defaultdict(list)
    for r in conn.execute("SELECT release_id, ticker FROM releases r JOIN companies c USING(ticker) "
                          "WHERE c.pilot=1 AND r.text IS NOT NULL ORDER BY release_id"):
        by_co[r["ticker"]].append(r["release_id"])
    cos = sorted(by_co)
    per, extra = divmod(n, len(cos))
    extras = set(rng.sample(cos, extra))
    picked = []
    for t in cos:
        picked += rng.sample(by_co[t], per + (t in extras))
    config.REVIEW_DIR.mkdir(parents=True, exist_ok=True)
    with open(config.REVIEW_DIR / f"{name}_sample.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["release_id", "ticker"])
        for rid in sorted(picked):
            w.writerow([rid, rid.split("_")[0]])
    return sorted(picked)


def _is_next_quarter(period: str) -> bool:
    """A single-quarter outlook ("next quarter", "FY2027 Q1", "fourth quarter"), not a full year."""
    p = (period or "").lower()
    return bool("next quarter" in p or re.search(r"q[1-4]", p)
                or re.search(r"(first|second|third|fourth) (fiscal )?quarter", p))


def flatten(data: dict) -> dict[str, object]:
    """Turn one extraction into comparable fields."""
    out: dict[str, object] = {}
    if not data:
        return out
    out["fiscal_period"] = data.get("fiscal_period")
    for a in data.get("actuals", []):
        key = f"actual_{a['metric']}_{a['basis']}"
        if a["metric"] == "revenue":
            key = "actual_revenue"
        out.setdefault(key, a["value"])
    for g in data.get("guidance_items", []):
        if g["metric"] == "other" or not _is_next_quarter(g.get("period", "")):
            continue
        base = f"guide_{g['metric']}" + ("" if g["metric"] == "revenue" else f"_{g['basis']}")
        out.setdefault(base + "_low", g["low"])
        out.setdefault(base + "_high", g["high"])
    out["guidance_direction"] = data.get("guidance_direction")
    out["revenue_direction_yoy"] = data.get("revenue_direction_yoy")
    out["tone"] = data.get("tone")
    out["themes"] = ",".join(sorted(data.get("themes", [])))
    out["major_one_off"] = "yes" if data.get("major_one_off") else "no"
    return out


def same(a, b) -> bool:
    if a is None or b is None or a == "" or b == "":
        return (a in (None, "")) and (b in (None, ""))
    try:
        fa, fb = float(a), float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()
    return abs(fa - fb) <= max(NUMERIC_TOL_ABS, NUMERIC_TOL_REL * max(abs(fa), abs(fb)))


def load(conn, model: str) -> dict[str, dict]:
    rows = conn.execute("SELECT release_id, status, json FROM extractions WHERE model=? AND prompt_version=?",
                        (model, config.PROMPT_VERSION))
    return {r["release_id"]: (json.loads(r["json"]) if r["status"] == "ok" else None) for r in rows}


def compare(conn, model_a: str, model_b: str, sample: list[str]) -> list[dict]:
    a, b = load(conn, model_a), load(conn, model_b)
    rows = []
    for rid in sample:
        fa, fb = flatten(a.get(rid)), flatten(b.get(rid))
        for field in sorted(set(fa) | set(fb)):
            va, vb = fa.get(field), fb.get(field)
            rows.append({"release_id": rid, "field": field, model_a: va, model_b: vb,
                         "agree": int(same(va, vb)), "reference": "", "note": ""})
    return rows


def write_compare(rows: list[dict], path=COMPARE_CSV) -> None:
    """Writes the side-by-side, keeping any reference values already filled in."""
    old = {}
    if path.exists():
        with open(path) as f:
            for r in csv.DictReader(f):
                old[(r["release_id"], r["field"])] = (r.get("reference", ""), r.get("note", ""))
    for r in rows:
        r["reference"], r["note"] = old.get((r["release_id"], r["field"]), ("", ""))
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


FIELD_GROUPS = {
    "actuals (revenue, margins, EPS)": lambda f: f.startswith("actual_"),
    "next-quarter guidance numbers": lambda f: f.startswith("guide_"),
    "fiscal period": lambda f: f == "fiscal_period",
    "guidance direction": lambda f: f == "guidance_direction",
    "revenue direction y/y": lambda f: f == "revenue_direction_yoy",
    "tone": lambda f: f == "tone",
    "themes (exact set)": lambda f: f == "themes",
    "major one-off flag": lambda f: f == "major_one_off",
}


def score(model_a: str, model_b: str, path=COMPARE_CSV) -> dict:
    """Accuracy per model and field group against the reference (shared answer where they agree)."""
    with open(path) as f:
        rows = list(csv.DictReader(f))
    res = {}
    for group, test in FIELD_GROUPS.items():
        g = [r for r in rows if test(r["field"])]
        if not g:
            continue
        stats = {"n": len(g), "agree": sum(int(r["agree"]) for r in g)}
        for m in (model_a, model_b):
            correct = 0
            for r in g:
                ref = r["reference"] if r["reference"] != "" else (r[model_a] if r["agree"] == "1" else None)
                if ref is None:
                    continue  # unresolved disagreement: counted as wrong for both
                if ref == "NULL":
                    ref = ""
                correct += same(r[m], ref)
            stats[m] = correct
        stats["unresolved"] = sum(1 for r in g if r["agree"] == "0" and r["reference"] == "")
        res[group] = stats
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sample")
    for c in ("compare", "score"):
        p = sub.add_parser(c)
        p.add_argument("model_a")
        p.add_argument("model_b")
    args = ap.parse_args()
    conn = db.connect()
    if args.cmd == "sample":
        ids = draw_sample(conn)
        print(f"{len(ids)} releases -> {config.REVIEW_DIR / 'phase3_sample.csv'}")
        return
    sample = [r["release_id"] for r in csv.DictReader(open(config.REVIEW_DIR / "phase3_sample.csv"))]
    if args.cmd == "compare":
        rows = compare(conn, args.model_a, args.model_b, sample)
        write_compare(rows)
        n_dis = sum(1 for r in rows if not r["agree"])
        print(f"{len(rows)} field comparisons, {n_dis} disagreements -> {COMPARE_CSV}")
        return
    res = score(args.model_a, args.model_b)
    print(f"{'field group':<34}{'n':>5}{'agree':>8}{args.model_a:>22}{args.model_b:>22}")
    for g, s in res.items():
        print(f"{g:<34}{s['n']:>5}{s['agree'] / s['n']:>8.0%}"
              f"{s[args.model_a] / s['n']:>22.0%}{s[args.model_b] / s['n']:>22.0%}"
              + (f"   ({s['unresolved']} unresolved)" if s["unresolved"] else ""))


if __name__ == "__main__":
    main()

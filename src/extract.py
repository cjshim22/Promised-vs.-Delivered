"""Phase 3: extract guidance, actuals, tone and themes from each release with Claude.

Design choices (short, for interviews):
- **Structured outputs.** The API is given a JSON schema (`output_config.format`), so every
  answer is valid JSON in the expected shape. We still check it (e.g. low <= high) and retry
  once on a bad answer, then mark the release `extract_failed`. One failure never stops a run.
- **Actuals carry their basis.** The brief's schema had one revenue / margin / EPS number plus a
  free-text basis note. Credibility scoring must compare GAAP with GAAP and non-GAAP with
  non-GAAP, so each actual is its own entry with a basis field instead.
- **Low effort.** Extraction is careful reading, not deep reasoning; low effort keeps the
  model's thinking (billed as output tokens) short. The model comparison checks that this holds up.
- **Every paid call goes through `budget`**: estimated before the run, refused if it would
  cross the $10 cap, and the real cost (from the API's token counts) is logged per release
  and per run.
- **Batch mode** (Message Batches API) is half price; used for anything bigger than a probe.

Run:
  python -m src.extract --model claude-haiku-5-5 --sample phase3 --estimate-only
  python -m src.extract --model claude-haiku-5-5 --sample phase3 --limit 3          # sync probe
  python -m src.extract --model claude-haiku-5-5 --sample phase3 --batch
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone

import config
from src import budget, db

SCHEMA_PROMPT_VERSION = config.PROMPT_VERSION

_NUM = {"type": ["number", "null"]}
SCHEMA = {
    "type": "object",
    "properties": {
        "ticker": {"type": "string"},
        "fiscal_period": {"type": ["string", "null"]},
        "actuals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "enum": ["revenue", "gross_margin", "operating_margin", "eps_diluted"]},
                    "value": _NUM,
                    "unit": {"type": "string", "enum": ["usd_millions", "percent", "usd_per_share"]},
                    "basis": {"type": "string", "enum": ["gaap", "non_gaap", "unclear"]},
                },
                "required": ["metric", "value", "unit", "basis"],
                "additionalProperties": False,
            },
        },
        "guidance_given": {"type": "boolean"},
        "guidance_direction": {"type": "string", "enum": config.GUIDANCE_DIRECTIONS},
        "guidance_items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "metric": {"type": "string", "enum": ["revenue", "eps", "gross_margin", "operating_margin", "other"]},
                    "period": {"type": "string"},
                    "low": _NUM,
                    "high": _NUM,
                    "unit": {"type": "string", "enum": ["usd_millions", "usd_per_share", "percent", "other"]},
                    "basis": {"type": "string", "enum": ["gaap", "non_gaap", "unclear"]},
                    "as_stated": {"type": "string"},
                },
                "required": ["metric", "period", "low", "high", "unit", "basis", "as_stated"],
                "additionalProperties": False,
            },
        },
        "revenue_direction_yoy": {"type": "string", "enum": ["up", "flat", "down", "unclear"]},
        "tone": {"type": "string", "enum": config.TONES},
        "tone_evidence": {"type": "string"},
        "themes": {"type": "array", "items": {"type": "string", "enum": config.THEMES}},
        "major_one_off": {"type": ["string", "null"]},
        "confidence": {"type": "integer"},
    },
    "required": ["ticker", "fiscal_period", "actuals", "guidance_given", "guidance_direction",
                 "guidance_items", "revenue_direction_yoy", "tone", "tone_evidence", "themes",
                 "major_one_off", "confidence"],
    "additionalProperties": False,
}


def load_prompt(version: str = config.PROMPT_VERSION) -> str:
    return (config.PROMPTS_DIR / f"extract_{version}.md").read_text()


def build_params(model: str, ticker: str, text: str, prompt: str) -> dict:
    return {
        "model": model,
        "max_tokens": config.MAX_OUTPUT_TOKENS,
        "system": prompt,
        "messages": [{
            "role": "user",
            "content": f"Ticker: {ticker}\n\n<release>\n{text}\n</release>",
        }],
        "output_config": {"effort": config.EXTRACTION_EFFORT,
                          "format": {"type": "json_schema", "schema": SCHEMA}},
    }


def validate(data: dict) -> list[str]:
    """Sanity checks the schema can't express. Empty list = fine."""
    problems = []
    for g in data.get("guidance_items", []):
        lo, hi = g.get("low"), g.get("high")
        if lo is not None and hi is not None and lo > hi:
            problems.append(f"guidance {g.get('metric')}: low {lo} > high {hi}")
    for a in data.get("actuals", []):
        v = a.get("value")
        if v is None:
            continue
        if a["unit"] == "percent" and not -100 <= v <= 100:
            problems.append(f"actual {a['metric']} {v}% out of range")
    if not 0 <= data.get("confidence", 0) <= 100:
        problems.append("confidence out of 0-100")
    return problems


def parse_message(msg) -> tuple[dict | None, str | None]:
    """(data, error). Never raises."""
    if getattr(msg, "stop_reason", None) == "refusal":
        return None, "refusal"
    if getattr(msg, "stop_reason", None) == "max_tokens":
        return None, "hit max_tokens"
    text = next((b.text for b in msg.content if getattr(b, "type", None) == "text"), None)
    if not text:
        return None, "no text block"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        return None, f"bad JSON: {exc}"
    problems = validate(data)
    if problems:
        return None, "; ".join(problems)
    return data, None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def start_run(conn, description: str, n: int) -> int:
    cur = conn.execute(
        "INSERT INTO runs (started_at, phase, description, n_items, n_ok, n_failed, status) "
        "VALUES (?, 'phase3', ?, ?, 0, 0, 'running')", (_now(), description, n))
    conn.commit()
    return cur.lastrowid


def add_spend(conn, run_id: int, tin: int, tout: int, cost: float) -> None:
    """Record spend the moment it happens, so the cap check always sees it."""
    conn.execute("UPDATE runs SET input_tokens = input_tokens + ?, output_tokens = output_tokens + ?, "
                 "cost_usd = cost_usd + ? WHERE run_id = ?", (tin, tout, cost, run_id))
    conn.commit()


def add_outcome(conn, run_id: int, ok: bool) -> None:
    conn.execute("UPDATE runs SET n_ok = n_ok + ?, n_failed = n_failed + ? WHERE run_id = ?",
                 (int(ok), int(not ok), run_id))
    conn.commit()


def finish_run(conn, run_id: int, status: str) -> None:
    conn.execute("UPDATE runs SET finished_at=?, status=? WHERE run_id=?", (_now(), status, run_id))
    conn.commit()


def save(conn, release_id, model, run_id, data, error, tin, tout, cost) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO extractions (release_id, model, prompt_version, run_id, status, json, "
        "input_tokens, output_tokens, cost_usd, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (release_id, model, config.PROMPT_VERSION, run_id, "ok" if data else "extract_failed",
         json.dumps(data) if data else json.dumps({"error": error}), tin, tout, cost, _now()))
    conn.commit()


def _call_sync(client, params: dict):
    return client.messages.create(**params)


def extract_one_sync(conn, client, run_id, model, row, prompt,
                     attempts: int = 1 + config.EXTRACT_RETRIES_ON_BAD_JSON, batch_usage=(0, 0, 0.0)) -> bool:
    """Extract one release synchronously, retrying once on a bad answer.

    Spend is logged per attempt; the release gets one row with the total cost of all attempts
    (batch_usage = what a failed batch attempt already cost, when this is the retry).
    """
    params = build_params(model, row["ticker"], row["text"], prompt)
    tin_total, tout_total, cost_total = batch_usage
    data, error = None, "not attempted"
    for _ in range(attempts):
        if budget.spent(conn) >= config.BUDGET_CAP_USD:
            error = "budget cap reached"
            break
        try:
            msg = _call_sync(client, params)
        except Exception as exc:  # network / API error: mark the release and move on
            error = f"API error: {type(exc).__name__}: {exc}"
            continue
        tin, tout, cost = budget.usage_cost(model, msg.usage)
        add_spend(conn, run_id, tin, tout, cost)
        tin_total += tin; tout_total += tout; cost_total += cost
        data, error = parse_message(msg)
        if data:
            break
    add_outcome(conn, run_id, bool(data))
    save(conn, row["release_id"], model, run_id, data, error, tin_total, tout_total, cost_total)
    return bool(data)


def run_sync(conn, client, model, rows, prompt, description) -> int:
    run_id = start_run(conn, description, len(rows))
    status = "done"
    for i, row in enumerate(rows, 1):
        if budget.spent(conn) >= config.BUDGET_CAP_USD:
            status = "stopped_at_budget_cap"
            break
        ok = extract_one_sync(conn, client, run_id, model, row, prompt)
        print(f"  [{i}/{len(rows)}] {row['release_id']}: {'ok' if ok else 'FAILED'}")
    finish_run(conn, run_id, status)
    return run_id


def custom_id(release_id: str) -> str:
    """Batch custom_id allows only letters, digits, '_' and '-', up to 64 characters."""
    return "".join(ch if ch.isalnum() or ch in "_-" else "_" for ch in release_id)[:64]


def run_batch(conn, client, model, rows, prompt, description, poll_seconds: int = 30) -> int:
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request

    run_id = start_run(conn, description + " (batch)", len(rows))
    by_cid = {custom_id(r["release_id"]): r for r in rows}
    assert len(by_cid) == len(rows), "custom_id collision"
    batch = client.messages.batches.create(requests=[
        Request(custom_id=cid, params=MessageCreateParamsNonStreaming(
            **build_params(model, r["ticker"], r["text"], prompt)))
        for cid, r in by_cid.items()])
    conn.execute("UPDATE runs SET description = description || ? WHERE run_id=?", (f" id={batch.id}", run_id))
    conn.commit()
    print(f"Batch {batch.id} submitted ({len(rows)} releases). Checking every {poll_seconds}s...")
    while client.messages.batches.retrieve(batch.id).processing_status != "ended":
        time.sleep(poll_seconds)
    # Reopen the DB after the wait: on the shared network folder a connection held open for
    # minutes can turn read-only, which once lost a paid batch's results (2026-11-30).
    conn = db.connect()
    return collect_batch(conn, client, model, run_id, batch.id, by_cid, prompt)


def collect_batch(conn, client, model, run_id, batch_id, by_cid, prompt) -> int:
    """Save a finished batch's results. Also used to recover a run whose saving step failed."""
    for res in client.messages.batches.results(batch_id):
        row = by_cid[res.custom_id]
        if res.result.type == "succeeded":
            msg = res.result.message
            tin, tout, cost = budget.usage_cost(model, msg.usage, batch=True)
            add_spend(conn, run_id, tin, tout, cost)
            data, error = parse_message(msg)
            if data:
                add_outcome(conn, run_id, True)
                save(conn, row["release_id"], model, run_id, data, None, tin, tout, cost)
                continue
            usage = (tin, tout, cost)
        else:
            error, usage = f"batch result {res.result.type}", (0, 0, 0.0)
        print(f"  {row['release_id']}: {error}; retrying once, one at a time")
        extract_one_sync(conn, client, run_id, model, row, prompt, attempts=1, batch_usage=usage)
    finish_run(conn, run_id, "done")
    return run_id


def make_client():
    """Anthropic client using the project's own key.

    The key is read from SVD_ANTHROPIC_API_KEY (preferred: this cloud workspace reserves
    ANTHROPIC_* variables for itself) or ANTHROPIC_API_KEY (e.g. on your own computer via .env).
    """
    import os

    import anthropic
    from dotenv import load_dotenv

    load_dotenv(config.ROOT / ".env")
    key = os.getenv("SVD_ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit("No API key: set SVD_ANTHROPIC_API_KEY (or ANTHROPIC_API_KEY in .env).")
    return anthropic.Anthropic(api_key=key)


def recover_run(conn, client, run_id: int) -> int:
    """Collect results for a batch run that was paid for but not saved (no new API spend
    except a one-at-a-time retry for any release whose batch result failed)."""
    r = conn.execute("SELECT description, cost_usd, status FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if r is None or " id=msgbatch_" not in r["description"]:
        raise SystemExit(f"run {run_id} is not a batch run")
    if r["status"] == "done":
        raise SystemExit(f"run {run_id} is already done")
    if r["cost_usd"]:
        raise SystemExit(f"run {run_id} already has spend recorded; recovering would double-count it")
    batch_id = r["description"].split(" id=")[-1].strip()
    model = r["description"].split("model=")[1].split()[0]
    sample = r["description"].split()[1]
    ids = sample_ids(conn, sample)
    found = conn.execute("SELECT release_id, ticker, text FROM releases WHERE release_id IN (%s)"
                         % ",".join("?" * len(ids)), ids)
    rows = [dict(x) for x in found]
    by_cid = {custom_id(x["release_id"]): x for x in rows}
    print(f"Recovering run {run_id}: batch {batch_id}, model {model}")
    return collect_batch(conn, client, model, run_id, batch_id, by_cid, load_prompt())


def sample_ids(conn, name: str) -> list[str]:
    if name == "pilot":
        q = "SELECT release_id FROM releases r JOIN companies c USING(ticker) WHERE c.pilot=1 AND r.text IS NOT NULL"
        return [r[0] for r in conn.execute(q)]
    if name == "all":
        return [r[0] for r in conn.execute("SELECT release_id FROM releases WHERE text IS NOT NULL")]
    path = config.REVIEW_DIR / f"{name}_sample.csv"
    import csv
    with open(path) as f:
        return [r["release_id"] for r in csv.DictReader(f)]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", choices=sorted(config.PRICES_PER_MTOK))
    ap.add_argument("--recover-run", type=int, default=None,
                    help="save results of a finished batch run whose saving step failed (no new batch)")
    ap.add_argument("--sample", default="phase3", help="phase3 | pilot | all | <name> (data/review/<name>_sample.csv)")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--batch", action="store_true", help="use the Message Batches API (half price)")
    ap.add_argument("--estimate-only", action="store_true")
    ap.add_argument("--redo", action="store_true", help="re-extract releases that already have an ok result")
    ap.add_argument("--approve-over-100", action="store_true",
                    help="required for runs over BATCH_APPROVAL_THRESHOLD releases (needs Chris's OK)")
    args = ap.parse_args()

    conn = db.connect()
    if args.recover_run is not None:
        run_id = recover_run(conn, make_client(), args.recover_run)
        conn = db.connect()
        r = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        print(f"\nRun {run_id}: {r['n_ok']} ok, {r['n_failed']} failed, cost ${r['cost_usd']:.4f}")
        print(budget.report(conn))
        return
    if not args.model:
        ap.error("--model is required")
    ids = sample_ids(conn, args.sample)
    if not args.redo:
        done = {r[0] for r in conn.execute(
            "SELECT release_id FROM extractions WHERE model=? AND prompt_version=? AND status='ok'",
            (args.model, config.PROMPT_VERSION))}
        ids = [i for i in ids if i not in done]
    if args.limit:
        ids = ids[: args.limit]
    if not ids:
        print("Nothing to extract.")
        print(budget.report(conn))
        return
    rows = [conn.execute("SELECT release_id, ticker, text, text_chars FROM releases WHERE release_id=?",
                         (i,)).fetchone() for i in ids]
    prompt = load_prompt()
    est = budget.estimate(args.model, [r["text_chars"] for r in rows], len(prompt), args.batch)
    print(f"{len(rows)} releases, model {args.model}, prompt {config.PROMPT_VERSION}, "
          f"{'batch' if args.batch else 'one at a time'}. Estimated cost (pessimistic): ${est:.2f}")
    print(budget.report(conn))
    if args.estimate_only:
        return
    if len(rows) > config.BATCH_APPROVAL_THRESHOLD and not args.approve_over_100:
        raise SystemExit(f"{len(rows)} releases is over {config.BATCH_APPROVAL_THRESHOLD}: "
                         "needs Chris's OK, then re-run with --approve-over-100")
    budget.check(conn, est)

    client = make_client()
    desc = f"extract {args.sample} n={len(rows)} model={args.model} prompt={config.PROMPT_VERSION}"
    run = run_batch if args.batch else run_sync
    run_id = run(conn, client, args.model, rows, prompt, desc)
    r = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    print(f"\nRun {run_id}: {r['n_ok']} ok, {r['n_failed']} failed, "
          f"{r['input_tokens']:,} input + {r['output_tokens']:,} output tokens, cost ${r['cost_usd']:.4f}")
    if r["n_ok"]:
        print(f"Average per release: {r['input_tokens'] / len(rows):,.0f} in, "
              f"{r['output_tokens'] / len(rows):,.0f} out, ${r['cost_usd'] / len(rows):.4f}")
    print(budget.report(conn))


if __name__ == "__main__":
    main()

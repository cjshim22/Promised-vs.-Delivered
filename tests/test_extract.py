"""Phase 3 tests: no network, no real Claude calls (the client is a fake)."""

import json
from types import SimpleNamespace as NS

import pytest

import config
from src import accuracy, budget, db, extract

GOOD = {
    "ticker": "NVDA", "fiscal_period": "FY2027 Q3",
    "actuals": [{"metric": "revenue", "value": 115800, "unit": "usd_millions", "basis": "gaap"},
                {"metric": "gross_margin", "value": 74.8, "unit": "percent", "basis": "gaap"},
                {"metric": "gross_margin", "value": 74.9, "unit": "percent", "basis": "non_gaap"}],
    "guidance_given": True, "guidance_direction": "initiated",
    "guidance_items": [{"metric": "revenue", "period": "FY2027 Q4", "low": 124950, "high": 130050,
                        "unit": "usd_millions", "basis": "gaap", "as_stated": "$127.5 billion, plus or minus 2%"}],
    "revenue_direction_yoy": "up", "tone": "confident", "tone_evidence": "Our momentum is real.",
    "themes": ["ai_datacenter"], "major_one_off": None, "confidence": 90,
}


def msg(data, stop="end_turn", tin=9000, tout=1500):
    text = data if isinstance(data, str) else json.dumps(data)
    return NS(stop_reason=stop, content=[NS(type="thinking", thinking=""), NS(type="text", text=text)],
              usage=NS(input_tokens=tin, output_tokens=tout,
                       cache_creation_input_tokens=0, cache_read_input_tokens=0))


class FakeClient:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0
        self.messages = NS(create=self._create)

    def _create(self, **params):
        assert params["output_config"]["format"]["type"] == "json_schema"
        self.calls += 1
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    c.execute("INSERT INTO companies (ticker, sector, pilot) VALUES ('NVDA','semiconductors',1)")
    c.execute("INSERT INTO filings (accession, ticker) VALUES ('A1','NVDA')")
    c.execute("INSERT INTO releases (release_id, accession, ticker, text, text_chars) "
              "VALUES ('NVDA_A1','A1','NVDA','release text',12)")
    c.commit()
    return c


def row(conn):
    return conn.execute("SELECT * FROM releases WHERE release_id='NVDA_A1'").fetchone()


def test_cost_math():
    # 1M input + 1M output on Haiku = $0.10 + $0.50; batch halves it
    assert budget.cost_usd("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert budget.cost_usd("claude-haiku-5-5", 1_000_000, 1_000_000, batch=True) == pytest.approx(0.30)
    assert budget.cost_usd("claude-sonnet-5-5", 10_000, 2_000) == pytest.approx(0.04)


def test_unknown_model_has_no_price():
    with pytest.raises(budget.BudgetError):
        budget.cost_usd("some-other-model", 1, 1)


def test_budget_check_refuses_over_cap(conn):
    conn.execute("INSERT INTO runs (cost_usd) VALUES (9.50)")
    assert budget.check(conn, 0.40) == pytest.approx(0.10)
    with pytest.raises(budget.BudgetError):
        budget.check(conn, 0.60)


def test_good_extraction_saved_with_cost(conn):
    client = FakeClient([msg(GOOD)])
    run_id = extract.run_sync(conn, client, "claude-haiku-5-5", [row(conn)], "prompt", "t")
    e = conn.execute("SELECT * FROM extractions").fetchone()
    assert e["status"] == "ok" and e["prompt_version"] == config.PROMPT_VERSION
    assert json.loads(e["json"])["fiscal_period"] == "FY2027 Q3"
    r = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    assert (r["n_ok"], r["n_failed"]) == (1, 0)
    assert r["cost_usd"] == pytest.approx(budget.cost_usd("claude-haiku-5-5", 9000, 1500))


def test_bad_json_retried_once_then_ok(conn):
    client = FakeClient([msg("{not json"), msg(GOOD)])
    extract.run_sync(conn, client, "claude-haiku-5-5", [row(conn)], "prompt", "t")
    assert client.calls == 2
    e = conn.execute("SELECT * FROM extractions").fetchone()
    assert e["status"] == "ok"
    assert e["cost_usd"] == pytest.approx(2 * budget.cost_usd("claude-haiku-5-5", 9000, 1500))


def test_two_failures_mark_extract_failed_without_crashing(conn):
    bad = dict(GOOD, guidance_items=[dict(GOOD["guidance_items"][0], low=200, high=100)])
    client = FakeClient([msg(bad), RuntimeError("network down")])
    extract.run_sync(conn, client, "claude-haiku-5-5", [row(conn)], "prompt", "t")
    e = conn.execute("SELECT * FROM extractions").fetchone()
    assert e["status"] == "extract_failed"
    r = conn.execute("SELECT * FROM runs").fetchone()
    assert (r["n_ok"], r["n_failed"]) == (0, 1)


def test_refusal_is_a_failure_not_a_crash():
    data, err = extract.parse_message(msg("", stop="refusal"))
    assert data is None and err == "refusal"


def test_run_stops_at_budget_cap(conn):
    conn.execute("INSERT INTO runs (cost_usd) VALUES (?)", (config.BUDGET_CAP_USD,))
    conn.commit()
    client = FakeClient([msg(GOOD)])
    run_id = extract.run_sync(conn, client, "claude-haiku-5-5", [row(conn)], "prompt", "t")
    assert client.calls == 0
    assert conn.execute("SELECT status FROM runs WHERE run_id=?", (run_id,)).fetchone()[0] == "stopped_at_budget_cap"


def test_custom_id_is_api_safe():
    cid = extract.custom_id("NVDA_0001045810-26-000123")
    assert cid == "NVDA_0001045810-26-000123"
    assert extract.custom_id("X.Y:Z") == "X_Y_Z"


def test_flatten_and_compare_fields():
    f = accuracy.flatten(GOOD)
    assert f["actual_revenue"] == 115800
    assert f["actual_gross_margin_non_gaap"] == 74.9
    assert f["guide_revenue_low"] == 124950 and f["guide_revenue_high"] == 130050
    assert accuracy.same(74.9, "74.90") and accuracy.same(2.68, 2.679)
    assert not accuracy.same(74.9, 75.4)
    assert accuracy.same(None, "")


def test_full_year_guide_not_treated_as_next_quarter():
    assert accuracy._is_next_quarter("FY2027 Q1")
    assert accuracy._is_next_quarter("next quarter")
    assert accuracy._is_next_quarter("fourth fiscal quarter")
    assert not accuracy._is_next_quarter("FY2027")
    assert not accuracy._is_next_quarter("full year 2026")


def test_schema_is_strict():
    assert extract.SCHEMA["additionalProperties"] is False
    assert set(extract.SCHEMA["required"]) == set(extract.SCHEMA["properties"])


def test_recover_run_saves_paid_batch_without_resubmitting(conn):
    # A batch run that was paid for but whose results were never saved (spend 0, status running)
    conn.execute("INSERT INTO runs (started_at, phase, description, n_items, n_ok, n_failed, status, "
                 "input_tokens, output_tokens, cost_usd) VALUES ('t','phase3', "
                 "'extract pilot n=1 model=claude-sonnet-5-5 prompt=v1 (batch) id=msgbatch_X',1,0,0,'running',0,0,0)")
    conn.commit()
    run_id = conn.execute("SELECT max(run_id) FROM runs").fetchone()[0]
    result = NS(custom_id="NVDA_A1", result=NS(type="succeeded", message=msg(GOOD)))
    asked = []
    client = NS(messages=NS(batches=NS(results=lambda bid: asked.append(bid) or [result],
                                       create=lambda **k: pytest.fail("must not resubmit"))))
    extract.recover_run(conn, client, run_id)
    assert asked == ["msgbatch_X"]
    assert conn.execute("SELECT status FROM extractions WHERE release_id='NVDA_A1'").fetchone()[0] == "ok"
    r = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    assert r["status"] == "done" and r["n_ok"] == 1
    assert r["cost_usd"] == pytest.approx(budget.cost_usd("claude-sonnet-5-5", 9000, 1500, batch=True))
    with pytest.raises(SystemExit):  # a second recovery would double-count spend
        extract.recover_run(conn, client, run_id)

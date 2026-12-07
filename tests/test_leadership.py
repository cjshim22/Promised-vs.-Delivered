"""Leadership-change module tests. No network, no real Claude calls."""

import json
from types import SimpleNamespace as NS

import pytest

import config
from src import db, leadership


def test_item_section_skips_table_of_contents():
    text = ("Item 5.02. | Departure of Directors | 3\nSIGNATURES | 4\n\nTable of Contents\n\n"
            "Item 5.02. Departure of Directors or Certain Officers\nOn May 1 the CFO retired.\n"
            "Item 9.01 Financial Statements\nexhibits")
    sec = leadership.item_section(text)
    assert "CFO retired" in sec and "9.01" not in sec


def test_officer_keyword_ignores_vice_president():
    assert not leadership.OFFICER_WORDS.search("Jane Doe, Executive Vice President of Sales, resigned")
    assert leadership.OFFICER_WORDS.search("appointed President and Chief Executive Officer")
    assert leadership.OFFICER_WORDS.search("the Company's principal financial officer")


def test_tier():
    assert leadership.tier(["ceo", "president"]) == "primary"
    assert leadership.tier(["cfo"]) == "primary"
    assert leadership.tier(["coo", "president"]) == "secondary"


@pytest.fixture
def conn(tmp_path):
    c = db.connect(tmp_path / "t.db")
    c.execute("INSERT INTO companies (ticker, sector, pilot) VALUES ('X','semiconductors',1)")
    c.commit()
    return c


def change(person, roles, kind="departure", interim="permanent"):
    return {"person": person, "roles": roles, "change": kind, "interim": interim, "origin": "not_applicable",
            "timing": "sudden", "effective_date": None, "reason_stated": None, "evidence": "q"}


def _filing(conn, acc, day, changes):
    conn.execute("INSERT INTO leadership_filings (accession, ticker, filing_date, acceptance_et, items, status) "
                 "VALUES (?,?,?,?,?, 'classified')", (acc, "X", day, day + "T17:00:00-05:00", "5.02"))
    leadership.save_changes(conn, acc, "X", {"changes": changes})
    conn.commit()


def test_ceo_who_is_also_president_is_one_change(conn):
    _filing(conn, "A1", "2025-01-10", [change("Pat Smith", ["ceo"]), change("Pat Smith", ["president"])])
    rows = conn.execute("SELECT roles, tier FROM leadership_changes").fetchall()
    assert [(r["roles"], r["tier"]) for r in rows] == [("ceo,president", "primary")]


def test_repeated_filing_counts_once(conn):
    _filing(conn, "A1", "2025-01-10", [change("Pat Smith", ["ceo"])])
    _filing(conn, "A2", "2025-01-11", [change("Pat Smith", ["ceo"])])           # 8-K/A repeat
    _filing(conn, "A3", "2025-09-01", [change("Lee Wu", ["coo"], "appointment")])
    evs = leadership.events(conn, ["X"])
    assert [e["accession"] for e in evs] == ["A1", "A3"]
    assert [e["tier"] for e in evs] == ["primary", "secondary"]


def test_parse_rejects_change_without_officer_role():
    msg = NS(stop_reason="end_turn", content=[NS(type="text", text=json.dumps(
        {"changes": [change("Board Member", [])]}))])
    data, err = leadership.parse(msg)
    assert data is None and "no top-officer role" in err


def test_classify_refuses_over_budget(conn, monkeypatch):
    conn.execute("INSERT INTO leadership_filings (accession, ticker, filing_date, text, officer_mention, status) "
                 "VALUES ('A1','X','2025-01-10', ?, 1, 'fetched')", ("x" * 30000,))
    conn.execute("INSERT INTO runs (cost_usd) VALUES (?)", (config.BUDGET_CAP_USD - 0.001,))
    conn.commit()
    client = NS(messages=NS(create=lambda **k: pytest.fail("must not call Claude")))
    with pytest.raises(Exception, match="refusing to run"):
        leadership.classify(conn, client, "claude-sonnet-5-5")

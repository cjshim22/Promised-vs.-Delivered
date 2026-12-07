"""Spending guard for Claude API calls.

Why a separate module: every paid call in the project goes through these few functions, so the
$10 cap is enforced in one place and can be tested without any network.
Money already spent = the sum of `runs.cost_usd` in the DB (each run records its real cost from
the token counts the API returns).
"""

from __future__ import annotations

import config


class BudgetError(RuntimeError):
    """Raised when a run would push total spend past the cap."""


def price(model: str) -> tuple[float, float]:
    if model not in config.PRICES_PER_MTOK:
        raise BudgetError(f"no price on file for {model}; add it to PRICES_PER_MTOK first")
    return config.PRICES_PER_MTOK[model]


def cost_usd(model: str, input_tokens: int, output_tokens: int, batch: bool = False) -> float:
    pin, pout = price(model)
    c = (input_tokens * pin + output_tokens * pout) / 1_000_000
    return c * (config.BATCH_DISCOUNT if batch else 1.0)


def usage_cost(model: str, usage, batch: bool = False) -> tuple[int, int, float]:
    """(input_tokens, output_tokens, cost) from an API usage object.

    Cache writes/reads are counted at the full input price: slightly pessimistic, never low.
    """
    tin = (getattr(usage, "input_tokens", 0) or 0) \
        + (getattr(usage, "cache_creation_input_tokens", 0) or 0) \
        + (getattr(usage, "cache_read_input_tokens", 0) or 0)
    tout = getattr(usage, "output_tokens", 0) or 0
    return tin, tout, cost_usd(model, tin, tout, batch)


def spent(conn) -> float:
    row = conn.execute("SELECT COALESCE(SUM(cost_usd), 0) FROM runs").fetchone()
    return float(row[0])


def estimate(model: str, texts_chars: list[int], prompt_chars: int, batch: bool) -> float:
    """Pessimistic cost estimate for extracting a list of releases."""
    tin = sum((c + prompt_chars) / config.CHARS_PER_TOKEN_ESTIMATE for c in texts_chars)
    tout = config.EST_OUTPUT_TOKENS_PER_RELEASE * len(texts_chars)
    return cost_usd(model, int(tin), int(tout), batch)


def check(conn, estimated: float, cap: float = config.BUDGET_CAP_USD) -> float:
    """Refuse a run whose estimate would cross the cap. Returns the money left after it."""
    already = spent(conn)
    if already + estimated > cap:
        raise BudgetError(
            f"refusing to run: spent ${already:.2f} + estimated ${estimated:.2f} "
            f"would exceed the ${cap:.2f} cap")
    return cap - already - estimated


def report(conn) -> str:
    s = spent(conn)
    return (f"Total Claude API spend so far: ${s:.4f} of the ${config.BUDGET_CAP_USD:.2f} cap "
            f"(target ${config.BUDGET_TARGET_USD:.2f}). Keep a monthly spending cap set in the "
            f"Claude Console as a second safety net.")

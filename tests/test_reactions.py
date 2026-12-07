"""Excess-return math for total and tradeable reactions on a fixed price table."""
from datetime import date

import pandas as pd
import pytest

from src.reactions import compute, volume_ratio, window_returns
from src.timing import ReleaseTiming

DAYS = pd.bdate_range("2025-01-01", periods=60)  # plain business days are fine for math tests


def frame(opens, closes, vols=None):
    n = len(opens)
    return pd.DataFrame({"Open": opens, "Close": closes, "Volume": vols or [100] * n}, index=DAYS[:n])


# Day index 40 is day 0. Prior close is index 39 (AMC the evening before).
STOCK_CLOSE = [100.0] * 40 + [110.0, 121.0] + [121.0] * 18
STOCK_OPEN = [100.0] * 40 + [105.0, 115.0] + [121.0] * 18
BENCH_CLOSE = [50.0] * 40 + [51.0, 52.0] + [52.0] * 18
BENCH_OPEN = [50.0] * 40 + [50.5, 51.5] + [52.0] * 18

AMC = ReleaseTiming("amc", DAYS[40].date(), DAYS[39].date(), DAYS[40].date())


def test_total_and_tradeable_raw():
    r = window_returns(frame(STOCK_OPEN, STOCK_CLOSE), AMC, horizons=[0, 1, 5, 20])
    assert r[("total", 0)] == pytest.approx(0.10)              # 110/100 - 1
    assert r[("tradeable", 0)] == pytest.approx(110 / 105 - 1)  # from the first open
    assert r[("total", 1)] == pytest.approx(0.21)
    assert r[("tradeable", 1)] == pytest.approx(121 / 105 - 1)
    assert r[("total", 20)] is None                           # beyond the data: left empty


def test_excess_is_stock_minus_benchmark_same_window():
    rr = compute("X_1", "X", AMC, frame(STOCK_OPEN, STOCK_CLOSE), frame(BENCH_OPEN, BENCH_CLOSE),
                 frame(BENCH_OPEN, BENCH_CLOSE))
    assert rr.vs_main[("total", 0)] == pytest.approx(0.10 - 0.02)
    assert rr.vs_main[("tradeable", 0)] == pytest.approx((110 / 105 - 1) - (51 / 50.5 - 1))
    assert rr.vs_main[("total", 1)] == pytest.approx(0.21 - 0.04)
    # "already priced in" gap = total - tradeable
    gap = rr.vs_main[("total", 1)] - rr.vs_main[("tradeable", 1)]
    assert gap == pytest.approx((0.21 - 0.04) - ((121 / 105 - 1) - (52 / 50.5 - 1)))


def test_during_market_tradeable_starts_next_day():
    t = ReleaseTiming("during_market", DAYS[40].date(), DAYS[39].date(), DAYS[41].date(), "check")
    r = window_returns(frame(STOCK_OPEN, STOCK_CLOSE), t, horizons=[0, 1])
    assert r[("tradeable", 0)] is None                        # can't trade before the next open
    assert r[("tradeable", 1)] == pytest.approx(121 / 115 - 1)


def test_missing_day0_gives_no_values():
    t = ReleaseTiming("amc", date(2030, 1, 2), date(2030, 1, 1), date(2030, 1, 2))
    assert all(v is None for v in window_returns(frame(STOCK_OPEN, STOCK_CLOSE), t).values())


def test_volume_ratio():
    vols = [100] * 40 + [300] + [100] * 19
    v0, avg, ratio = volume_ratio(frame(STOCK_OPEN, STOCK_CLOSE, vols), DAYS[40].date(), lookback=30)
    assert (v0, avg, ratio) == (300, 100, 3.0)

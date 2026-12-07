"""BMO/AMC classification and day 0, including holidays, early closes and the DST switch."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from src.timing import classify

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


def at(y, m, d, hh, mm, tz=ET):
    return datetime(y, m, d, hh, mm, tzinfo=tz)


def test_amc_regular_day():
    t = classify(at(2025, 8, 27, 16, 21))        # Wed after the close
    assert (t.session, t.day0, t.prior_close, t.first_open) == ("amc", date(2025, 8, 28), date(2025, 8, 27), date(2025, 8, 28))


def test_bmo_regular_day():
    t = classify(at(2025, 10, 22, 7, 0))         # Wed pre-market
    assert (t.session, t.day0, t.prior_close, t.first_open) == ("bmo", date(2025, 10, 22), date(2025, 10, 21), date(2025, 10, 22))


def test_exactly_at_close_is_amc():
    assert classify(at(2025, 8, 27, 16, 0)).session == "amc"


def test_amc_before_thanksgiving_skips_holiday():
    t = classify(at(2025, 11, 26, 16, 5))        # Thanksgiving is Thu 2025-11-27
    assert t.day0 == date(2025, 11, 28) and t.prior_close == date(2025, 11, 26)


def test_after_early_close_counts_as_amc():
    t = classify(at(2025, 11, 28, 13, 30))       # market closed at 13:00 on Black Friday
    assert t.session == "amc" and t.day0 == date(2025, 12, 1)


def test_holiday_release_goes_to_next_session():
    t = classify(at(2025, 7, 4, 8, 0))           # Independence Day
    assert (t.session, t.day0, t.prior_close, t.first_open) == ("non_trading_day", date(2025, 7, 7), date(2025, 7, 3), date(2025, 7, 7))


def test_weekend_release():
    t = classify(at(2025, 11, 29, 10, 0))        # Saturday
    assert t.day0 == date(2025, 12, 1) and t.prior_close == date(2025, 11, 28)


def test_bmo_monday_prior_close_is_friday():
    t = classify(at(2025, 12, 1, 7, 0))
    assert t.prior_close == date(2025, 11, 28)


@pytest.mark.parametrize("ts, expected", [
    (at(2025, 3, 7, 9, 15), "bmo"),                    # Fri before DST starts (EST)
    (at(2025, 3, 10, 9, 15), "bmo"),                   # Mon after DST starts (EDT)
    (at(2025, 3, 10, 9, 45), "during_market"),
    (at(2025, 3, 10, 13, 20, UTC), "bmo"),             # 09:20 EDT given in UTC
    (at(2025, 3, 7, 14, 20, UTC), "bmo"),              # 09:20 EST given in UTC
    (at(2025, 3, 10, 14, 20, UTC), "during_market"),   # 10:20 EDT; a naive "UTC-5" rule would say BMO
    (at(2025, 11, 3, 16, 5), "amc"),                   # Mon after DST ends
    (at(2025, 11, 3, 20, 55, UTC), "during_market"),   # 15:55 EST
])
def test_dst_switch(ts, expected):
    assert classify(ts).session == expected


def test_during_market_is_flagged_and_tradeable_starts_next_open():
    t = classify(at(2025, 8, 27, 11, 0))
    assert t.session == "during_market" and t.flag
    assert t.day0 == date(2025, 8, 27) and t.first_open == date(2025, 8, 28)


def test_missing_or_naive_timestamp_is_unclear_not_guessed():
    assert classify(None).session == "unclear"
    assert classify(datetime(2025, 8, 27, 16, 0)).session == "unclear"


def test_last_completed_session_skips_open_market_and_weekends():
    from datetime import date, datetime
    from src.timing import ET, last_completed_session
    # Monday 2026-11-30 at 13:30 ET: market still open, so the last finished session is Fri 11-27
    assert last_completed_session(datetime(2026, 11, 30, 13, 30, tzinfo=ET)) == date(2026, 11, 27)
    # Same Monday after the close
    assert last_completed_session(datetime(2026, 11, 30, 16, 30, tzinfo=ET)) == date(2026, 11, 30)
    # Sunday: last session is Friday
    assert last_completed_session(datetime(2026, 11, 29, 12, 0, tzinfo=ET)) == date(2026, 11, 27)

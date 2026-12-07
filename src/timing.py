"""When did the market first see each release, and which trading day is "day 0"?

Rules (all America/New_York, using the NYSE calendar so holidays, early closes and the
daylight-saving switch are handled by a maintained library rather than hand-coded dates):

| Accepted                         | session          | day 0        | prior close     | first open    |
|----------------------------------|------------------|--------------|-----------------|---------------|
| before the open on a trading day | bmo              | same day     | previous session| same day      |
| at/after the close               | amc              | next session | same day        | next session  |
| during market hours              | during_market    | same day     | previous session| next session  |
| weekend / holiday                | non_trading_day  | next session | last session    | next session  |

"Prior close" anchors the **total** reaction; "first open" anchors the **tradeable** one.
During-market releases are flagged: an SEC acceptance during the day often means the press
release went out pre-market and the 8-K was filed later, so the label needs a human check.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd

import config

ET = ZoneInfo(config.MARKET_TZ)
DURING_MARKET_FLAG = ("check: accepted during market hours; the press release may have gone out "
                      "pre-market before the 8-K was filed")


@dataclass(frozen=True)
class ReleaseTiming:
    session: str                 # bmo | amc | during_market | non_trading_day | unclear
    day0: date | None
    prior_close: date | None     # session whose close anchors the total reaction
    first_open: date | None      # session whose open anchors the tradeable reaction
    flag: str | None = None


@lru_cache(maxsize=4)
def calendar(name: str = config.MARKET_CALENDAR):
    return xcals.get_calendar(name)


def _d(ts) -> date:
    return pd.Timestamp(ts).date()


def classify(accepted: datetime | str | None, cal=None) -> ReleaseTiming:
    if accepted is None or accepted == "":
        return ReleaseTiming("unclear", None, None, None, "no acceptance timestamp")
    if isinstance(accepted, str):
        accepted = datetime.fromisoformat(accepted)
    if accepted.tzinfo is None:
        return ReleaseTiming("unclear", None, None, None, "timestamp has no time zone")
    cal = cal or calendar()
    t = pd.Timestamp(accepted).tz_convert("UTC")
    d = pd.Timestamp(accepted.astimezone(ET).date())

    if not cal.is_session(d):
        nxt = cal.date_to_session(d, direction="next")
        prev = cal.date_to_session(d, direction="previous")
        return ReleaseTiming("non_trading_day", _d(nxt), _d(prev), _d(nxt))

    open_, close = cal.session_open(d), cal.session_close(d)  # UTC, DST/early-close aware
    if t < open_:
        return ReleaseTiming("bmo", _d(d), _d(cal.previous_session(d)), _d(d))
    if t >= close:
        nxt = cal.next_session(d)
        return ReleaseTiming("amc", _d(nxt), _d(d), _d(nxt))
    return ReleaseTiming("during_market", _d(d), _d(cal.previous_session(d)),
                         _d(cal.next_session(d)), DURING_MARKET_FLAG)


def last_completed_session(now: datetime | None = None, cal=None) -> date:
    """Most recent NYSE session whose close has already happened.

    Why: if the pipeline runs while the market is open, Yahoo returns today's half-finished
    bar. Caching it would freeze an intraday price as if it were the close.
    """
    cal = cal or calendar()
    now = pd.Timestamp(now or datetime.now(ET))
    if now.tzinfo is None:
        now = now.tz_localize(ET)
    d = pd.Timestamp(now.tz_convert(ET).date())
    s = cal.date_to_session(d, direction="previous")
    if cal.session_close(s) > now.tz_convert("UTC"):
        s = cal.previous_session(s)
    return _d(s)


def label(timing: ReleaseTiming) -> str:
    """Short label used in reports: BMO / AMC / during market / unclear."""
    return {"bmo": "BMO", "amc": "AMC", "non_trading_day": "AMC (non-trading day)",
            "during_market": "during market", "unclear": "unclear"}[timing.session]

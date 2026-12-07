"""Daily prices from Yahoo Finance (via yfinance), cached to CSV.

Why adjusted prices: `auto_adjust=True` adjusts both open and close for splits and dividends
(NVDA and AVGO both split in 2024), so a 10-for-1 split never looks like a -90% day.
Why cache: prices for past dates don't change, and the cache makes every run reproducible.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd

import config

PRICE_CACHE = config.DATA_DIR / "cache" / "prices"


def _cache_file(ticker: str) -> Path:
    return PRICE_CACHE / f"{ticker.upper()}.csv"


def load_cached(ticker: str) -> pd.DataFrame | None:
    f = _cache_file(ticker)
    if not f.exists():
        return None
    df = pd.read_csv(f, parse_dates=["Date"], index_col="Date")
    return df


def get_prices(ticker: str, start: date, end: date, refresh: bool = False) -> pd.DataFrame:
    """Daily Open/Close/Volume (split- and dividend-adjusted), index = session date."""
    cached = None if refresh else load_cached(ticker)
    if cached is not None and len(cached) and cached.index.min().date() <= start and cached.index.max().date() >= end:
        return cached.loc[str(start):str(end)]

    import yfinance as yf  # imported lazily so tests never touch the network

    raw = yf.download(ticker, start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                      auto_adjust=True, progress=False, actions=False)
    if raw is None or raw.empty:
        raise RuntimeError(f"no price data returned for {ticker}")
    if isinstance(raw.columns, pd.MultiIndex):  # newer yfinance returns (field, ticker) columns
        raw.columns = raw.columns.get_level_values(0)
    df = raw[["Open", "Close", "Volume"]].copy()
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    df.index.name = "Date"
    df = df.loc[:str(end)]  # belt and braces: nothing after the requested end date
    PRICE_CACHE.mkdir(parents=True, exist_ok=True)
    df.to_csv(_cache_file(ticker))
    return df

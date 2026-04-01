"""
data/macro.py — Macroeconomic data from FRED API.
Fetches unemployment rate, yield curve spread, and history for charting.
"""
import logging
from datetime import datetime, timedelta

import pandas as pd

from data.cache import cache_get, cache_set

logger = logging.getLogger(__name__)

CACHE_TTL = 3600  # 1 hour — macro data updates infrequently

# Module-level store for stale-cache fallback (expired entries stay in _store)
from data.cache import _store as _cache_store


def _get_fred(api_key: str):
    """Return a fredapi.Fred instance."""
    try:
        from fredapi import Fred
        return Fred(api_key=api_key)
    except ImportError:
        logger.error("fredapi not installed. Run: pip install fredapi")
        raise


def get_unemployment_rate(api_key: str) -> tuple:
    """
    Returns (latest_rate, release_date) from FRED series UNRATE.
    Example: (4.2, "2026-02-01")
    """
    key = "unemployment"
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        fred = _get_fred(api_key)
        series = fred.get_series("UNRATE").dropna()
        result = (float(series.iloc[-1]), series.index[-1].strftime("%Y-%m-%d"))
        cache_set(key, result, CACHE_TTL)
        return result
    except Exception as e:
        logger.error(f"FRED error fetching unemployment rate: {e}")
        stale = _cache_store.get(key)
        if stale:
            logger.warning("Using stale unemployment data")
            return stale[0]
        return (0.0, "unknown")


def get_yield_curve_spread(api_key: str) -> tuple:
    """
    Returns (spread_10yr_minus_2yr, rate_10yr, rate_2yr).
    Positive = normal curve. Negative = inverted.
    """
    key = "yield_curve_spread"
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        fred = _get_fred(api_key)
        rate_10yr = float(fred.get_series("DGS10").dropna().iloc[-1])
        rate_2yr = float(fred.get_series("DGS2").dropna().iloc[-1])
        result = (rate_10yr - rate_2yr, rate_10yr, rate_2yr)
        cache_set(key, result, CACHE_TTL)
        return result
    except Exception as e:
        logger.error(f"FRED error fetching yield curve: {e}")
        stale = _cache_store.get(key)
        if stale:
            logger.warning("Using stale yield curve data")
            return stale[0]
        return (0.0, 0.0, 0.0)


def get_yield_curve_history(api_key: str, days: int = 365) -> pd.DataFrame:
    """
    Returns DataFrame of daily yield curve spread for charting.
    Columns: date, spread, rate_2yr, rate_10yr
    """
    key = f"yield_curve_history_{days}"
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        fred = _get_fred(api_key)
        start = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
        r10 = fred.get_series("DGS10", observation_start=start).dropna()
        r2 = fred.get_series("DGS2", observation_start=start).dropna()
        df = pd.DataFrame({"rate_10yr": r10, "rate_2yr": r2}).dropna()
        df["spread"] = df["rate_10yr"] - df["rate_2yr"]
        df.index.name = "date"
        df = df.reset_index()
        cache_set(key, df, CACHE_TTL)
        return df
    except Exception as e:
        logger.error(f"FRED error fetching yield curve history: {e}")
        return pd.DataFrame(columns=["date", "spread", "rate_2yr", "rate_10yr"])


def check_yield_curve_uninversion(api_key: str) -> bool:
    """
    Returns True if the yield curve just uninverted within the last 30 days
    after being negative for 60+ days.
    This is the recession trigger — the uninversion, not the inversion.
    """
    try:
        df = get_yield_curve_history(api_key, days=120)
        if df.empty or len(df) < 10:
            return False

        recent_30 = df.tail(30)
        prior_60 = df.iloc[-(90):-30] if len(df) >= 90 else df.iloc[:max(1, len(df)-30)]

        # Check if spread was negative for majority of prior 60 days
        was_inverted = (prior_60["spread"] < 0).sum() >= len(prior_60) * 0.7

        # Check if spread is now positive in recent 30 days
        now_positive = (recent_30["spread"] > 0).any()

        return was_inverted and now_positive
    except Exception as e:
        logger.error(f"Error checking yield curve uninversion: {e}")
        return False

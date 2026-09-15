"""
data/market.py — Market price data via yfinance.
"""
import time
import logging

import pandas as pd
import yfinance as yf

from data.cache import cache_get, cache_set

logger = logging.getLogger(__name__)

CACHE_TTL = 900  # 15 minutes
# Yahoo no longer serves this discontinued Fidelity share class.  Keep it in
# holdings records, but do not repeatedly ask Yahoo for a quote it cannot
# provide.  It is reported once as unavailable rather than poisoning a batch.
UNAVAILABLE_YAHOO_TICKERS = {"FLCAX"}


def _as_series(obj):
    """yfinance's column-per-ticker frame makes data["Close"] a 1-column
    DataFrame even for a single ticker on recent versions, instead of a
    plain Series — .iloc[-1] on that then returns a 1-element Series
    instead of a scalar (float() on that raises on pandas 3.x, only warns
    on 2.x). Normalizes either shape down to a Series."""
    if isinstance(obj, pd.DataFrame):
        return obj.iloc[:, 0]
    return obj


def get_all_tickers(config: dict) -> list:
    """Returns deduplicated list of all plan + existing holding tickers."""
    plan = config.get("tickers", {}).get("plan_positions", [])
    existing = config.get("tickers", {}).get("existing_holdings", [])
    return list(dict.fromkeys(plan + existing))


def get_weekly_change(ticker: str) -> float:
    """
    Returns % price change over the past 5 trading days.
    Negative means a drop (e.g. -3.2 = S&P fell 3.2%).
    """
    key = f"weekly_change_{ticker}"
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        time.sleep(0.5)
        data = yf.download(ticker, period="10d", interval="1d", progress=False, auto_adjust=True)
        if data.empty or len(data) < 2:
            logger.warning(f"Insufficient data for weekly change: {ticker}")
            return 0.0
        close = data["Close"].dropna()
        close = _as_series(close)
        if len(close) < 2:
            return 0.0
        # Index -6 gives price 5 trading days ago (5 intervals to index -1)
        start_price = float(close.iloc[-min(6, len(close))])
        end_price = float(close.iloc[-1])
        pct = (end_price - start_price) / start_price * 100
        cache_set(key, pct, CACHE_TTL)
        return pct
    except Exception as e:
        logger.error(f"yfinance error fetching weekly change for {ticker}: {e}")
        return 0.0


def get_current_prices(tickers: list) -> dict:
    """
    Returns {ticker: current_price} for all given tickers.
    Uses a single batched yf.download call instead of per-ticker requests.
    """
    if not tickers:
        return {}
    requested = list(dict.fromkeys(tickers))
    unavailable = sorted(set(requested) & UNAVAILABLE_YAHOO_TICKERS)
    if unavailable:
        logger.warning("Skipping Yahoo-unavailable ticker(s): %s", ", ".join(unavailable))
    tickers = [ticker for ticker in requested if ticker not in UNAVAILABLE_YAHOO_TICKERS]
    if not tickers:
        return {}
    key = f"prices_{'_'.join(sorted(tickers))}"
    cached = cache_get(key)
    if cached is not None:
        return cached

    prices = {}
    try:
        # Batch download all tickers in one call — much faster than per-ticker loop
        data = yf.download(tickers, period="1d", interval="1d", progress=False, auto_adjust=True)
        if not data.empty:
            close = data["Close"]
            if len(tickers) == 1:
                prices[tickers[0]] = float(_as_series(close.dropna()).iloc[-1])
            else:
                for ticker in tickers:
                    try:
                        val = close[ticker].dropna()
                        if not val.empty:
                            prices[ticker] = float(val.iloc[-1])
                    except (KeyError, IndexError):
                        logger.warning(f"No price data for {ticker}")
    except Exception as e:
        logger.error(f"yfinance batch price fetch failed: {e}")

    cache_set(key, prices, CACHE_TTL)
    return prices


def get_drawdown_from_52w_high(ticker: str) -> float:
    """
    Returns current % drawdown from the 52-week high (negative float).
    Formula: (current_price - 52w_high) / 52w_high * 100
    """
    key = f"drawdown_{ticker}"
    cached = cache_get(key)
    if cached is not None:
        return cached

    try:
        time.sleep(0.5)
        data = yf.download(ticker, period="1y", interval="1d", progress=False, auto_adjust=True)
        if data.empty:
            logger.warning(f"No 1y data for drawdown: {ticker}")
            return 0.0
        close = _as_series(data["Close"].dropna())
        high_52w = float(close.max())
        current = float(close.iloc[-1])
        drawdown = (current - high_52w) / high_52w * 100
        cache_set(key, drawdown, CACHE_TTL)
        return drawdown
    except Exception as e:
        logger.error(f"yfinance error fetching drawdown for {ticker}: {e}")
        return 0.0


def get_price_history(ticker: str, period: str = "1y") -> pd.DataFrame:
    """Returns OHLCV DataFrame for charting in the dashboard."""
    try:
        time.sleep(0.5)
        return yf.download(ticker, period=period, interval="1d", progress=False, auto_adjust=True)
    except Exception as e:
        logger.error(f"yfinance error fetching history for {ticker}: {e}")
        return pd.DataFrame()


def get_spy_weekly_change() -> float:
    """Convenience wrapper — weekly % change for ^GSPC (S&P 500)."""
    return get_weekly_change("^GSPC")

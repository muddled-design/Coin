"""
signals/sell.py — Sell, reduce, and trim signal evaluation.
Analyses individual holdings against price action, macro conditions,
and portfolio concentration limits.
"""
import logging
from data import market

logger = logging.getLogger(__name__)

# Thresholds
_TRIM_WEEKLY_GAIN    = 8.0    # Up 8%+ this week near 52w high → take partial profits
_TRIM_NEAR_HIGH      = -5.0   # Within 5% of 52w high counts as "near top"
_REDUCE_DRAWDOWN     = -20.0  # Individual stock down 20%+ from 52w high
_SELL_DRAWDOWN       = -35.0  # Individual stock down 35%+ → high conviction exit
_MOMENTUM_BREAK      = -7.0   # Weekly drop of 7%+ → sharp momentum break

_URGENCY_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
_SIGNAL_RANK  = {"SELL": 0, "REDUCE": 1, "TRIM": 2}


def evaluate_sell_signals(config: dict, profile: dict, macro_triggers: int = 0) -> list[dict]:
    """
    Returns a list of sell/reduce/trim recommendations sorted by urgency.

    Each item:
        ticker        str   — e.g. "NVDA"
        signal        str   — "SELL" | "REDUCE" | "TRIM"
        reason        str   — one-line explanation
        action        str   — specific thing the user should do
        urgency       str   — "HIGH" | "MEDIUM" | "LOW"
        weekly_change float — % this week
        drawdown      float — % from 52-week high (negative = below)
    """
    tickers = _all_tracked_tickers(config, profile)
    if not tickers:
        return []

    try:
        prices = market.get_current_prices(tickers)
    except Exception as e:
        logger.warning(f"sell_signals: price fetch failed: {e}")
        return []

    total_portfolio = profile.get("total_existing_portfolio") or 1
    max_single_pct  = profile.get("max_single_stock_pct", 15)

    signals = []

    for ticker in tickers:
        if not prices.get(ticker):
            continue

        try:
            weekly_change = market.get_weekly_change(ticker)
        except Exception:
            weekly_change = 0.0

        try:
            drawdown = market.get_drawdown_from_52w_high(ticker)
        except Exception:
            drawdown = 0.0

        position_value = _estimate_position_value(ticker, profile)
        position_pct   = (position_value / total_portfolio * 100) if total_portfolio else 0

        sig = _classify(ticker, weekly_change, drawdown, position_pct,
                        max_single_pct, macro_triggers)
        if sig:
            sig["weekly_change"] = weekly_change
            sig["drawdown"]      = drawdown
            signals.append(sig)

    signals.sort(key=lambda s: (_SIGNAL_RANK.get(s["signal"], 3),
                                _URGENCY_RANK.get(s["urgency"], 3)))
    return signals


def _classify(ticker, weekly_change, drawdown, position_pct,
              max_single_pct, macro_triggers):
    # ── Concentration risk ─────────────────────────────────────────────
    if position_pct > max_single_pct and position_pct > 0:
        return {
            "ticker":  ticker,
            "signal":  "TRIM",
            "reason":  f"Concentration: {position_pct:.0f}% of portfolio exceeds {max_single_pct}% limit",
            "action":  (f"Trim {ticker} — sell enough to bring it below "
                        f"{max_single_pct}% of total portfolio. "
                        f"Redeploy proceeds into underweight positions."),
            "urgency": "MEDIUM",
        }

    # ── Deep drawdown + elevated macro risk ────────────────────────────
    if drawdown <= _REDUCE_DRAWDOWN and macro_triggers >= 1:
        if drawdown <= _SELL_DRAWDOWN and macro_triggers >= 2:
            return {
                "ticker":  ticker,
                "signal":  "SELL",
                "reason":  (f"Down {abs(drawdown):.0f}% from 52-week high "
                            f"+ {macro_triggers}/3 recession triggers active"),
                "action":  (f"Exit {ticker}. The combination of a deep technical "
                            f"breakdown ({abs(drawdown):.0f}% below 52-week high) and "
                            f"{macro_triggers} active recession triggers is a high-conviction "
                            f"exit signal. Move proceeds to cash or BND."),
                "urgency": "HIGH",
            }
        return {
            "ticker":  ticker,
            "signal":  "REDUCE",
            "reason":  (f"Down {abs(drawdown):.0f}% from 52-week high "
                        f"+ {macro_triggers} recession trigger(s) active"),
            "action":  (f"Reduce {ticker} by 30–50%. "
                        f"Position is technically weak and macro headwinds are building. "
                        f"Hold proceeds in SGOV or BND until signals improve."),
            "urgency": "HIGH" if macro_triggers >= 2 else "MEDIUM",
        }

    # ── Sharp momentum break (no macro context needed) ─────────────────
    if weekly_change <= _MOMENTUM_BREAK:
        return {
            "ticker":  ticker,
            "signal":  "REDUCE",
            "reason":  f"Down {abs(weekly_change):.1f}% this week — sharp momentum break",
            "action":  (f"Consider cutting {ticker} by 25% if it fails to recover "
                        f"above last week's close in the first two sessions. "
                        f"A second consecutive weekly loss increases conviction."),
            "urgency": "MEDIUM",
        }

    # ── Strong gain near 52-week high (profit-taking) ──────────────────
    if weekly_change >= _TRIM_WEEKLY_GAIN and drawdown >= _TRIM_NEAR_HIGH:
        return {
            "ticker":  ticker,
            "signal":  "TRIM",
            "reason":  (f"Up {weekly_change:.1f}% this week, "
                        f"{abs(drawdown):.1f}% below 52-week high"),
            "action":  (f"Take partial profits on {ticker} — sell 20–25% of your position. "
                        f"A strong weekly move near the 52-week high often precedes a "
                        f"short-term pullback. Keep the rest for long-term exposure."),
            "urgency": "LOW",
        }

    return None


def _all_tracked_tickers(config: dict, profile: dict) -> list[str]:
    seen = {}
    for t in config.get("tickers", {}).get("plan_positions", []):
        seen[t] = True
    for t in config.get("tickers", {}).get("existing_holdings", []):
        seen[t] = True
    for h in profile.get("existing_holdings", []):
        if h.get("ticker"):
            seen[h["ticker"]] = True
        for p in h.get("positions", []):
            if p.get("ticker"):
                seen[p["ticker"]] = True
    return list(seen)


def _estimate_position_value(ticker: str, profile: dict) -> float:
    for h in profile.get("existing_holdings", []):
        if h.get("ticker") == ticker:
            return float(h.get("estimated_value") or 0)
        for p in h.get("positions", []):
            if p.get("ticker") == ticker:
                return float(p.get("estimated_value") or 0)
    return 0.0

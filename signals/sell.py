"""
signals/sell.py — Sell, reduce, and trim signal evaluation.
Analyses individual holdings against price action, macro conditions,
and portfolio concentration limits.
"""
from __future__ import annotations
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
        action        str   — specific thing the user should do (includes account + dollar amounts)
        urgency       str   — "HIGH" | "MEDIUM" | "LOW"
        weekly_change float — % this week
        drawdown      float — % from 52-week high (negative = below)
        account       str   — account name if known
        trim_value    float — dollar amount to sell (concentration signals only)
        trim_shares   float — approx shares to sell (concentration signals only)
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

        position_value, account_name = _get_holding_info(ticker, profile)
        position_pct   = (position_value / total_portfolio * 100) if total_portfolio else 0
        current_price  = float(prices.get(ticker) or 0)

        sig = _classify(ticker, weekly_change, drawdown, position_pct,
                        max_single_pct, macro_triggers,
                        position_value=position_value,
                        total_portfolio=total_portfolio,
                        current_price=current_price,
                        account=account_name)
        if sig:
            sig["weekly_change"] = weekly_change
            sig["drawdown"]      = drawdown
            signals.append(sig)

    signals.sort(key=lambda s: (_SIGNAL_RANK.get(s["signal"], 3),
                                _URGENCY_RANK.get(s["urgency"], 3)))
    return signals


def _classify(ticker, weekly_change, drawdown, position_pct,
              max_single_pct, macro_triggers,
              position_value=0.0, total_portfolio=0.0, current_price=0.0, account=""):
    acct = f" in {account}" if account else ""

    # ── Concentration risk ─────────────────────────────────────────────
    if position_pct > max_single_pct and position_pct > 0:
        max_allowed  = total_portfolio * max_single_pct / 100
        trim_value   = max(0.0, position_value - max_allowed)
        trim_shares  = round(trim_value / current_price, 2) if current_price > 0 else 0.0
        shares_str   = f" (~{trim_shares:.1f} shares)" if trim_shares > 0 else ""
        return {
            "ticker":      ticker,
            "signal":      "TRIM",
            "reason":      f"Concentration: {position_pct:.0f}% of portfolio exceeds {max_single_pct}% limit",
            "action":      (f"Sell ${trim_value:,.0f}{shares_str} of {ticker}{acct} "
                            f"to bring it from {position_pct:.0f}% down to {max_single_pct}% of portfolio. "
                            f"Redeploy proceeds into underweight positions."),
            "urgency":     "MEDIUM",
            "account":     account,
            "trim_value":  trim_value,
            "trim_shares": trim_shares,
        }

    # ── Deep drawdown + elevated macro risk ────────────────────────────
    if drawdown <= _REDUCE_DRAWDOWN and macro_triggers >= 1:
        sell_value  = round(position_value, 2)
        half_value  = round(position_value * 0.4, 2)
        half_shares = round(half_value / current_price, 2) if current_price > 0 else 0.0
        if drawdown <= _SELL_DRAWDOWN and macro_triggers >= 2:
            return {
                "ticker":      ticker,
                "signal":      "SELL",
                "reason":      (f"Down {abs(drawdown):.0f}% from 52-week high "
                                f"+ {macro_triggers}/3 recession triggers active"),
                "action":      (f"Exit {ticker}{acct} (full position, ~${sell_value:,.0f}). "
                                f"Deep technical breakdown ({abs(drawdown):.0f}% below 52-week high) "
                                f"plus {macro_triggers} active recession triggers — high-conviction exit. "
                                f"Move proceeds to BND or SGOV."),
                "urgency":     "HIGH",
                "account":     account,
                "trim_value":  sell_value,
                "trim_shares": round(sell_value / current_price, 2) if current_price > 0 else 0.0,
            }
        return {
            "ticker":      ticker,
            "signal":      "REDUCE",
            "reason":      (f"Down {abs(drawdown):.0f}% from 52-week high "
                            f"+ {macro_triggers} recession trigger(s) active"),
            "action":      (f"Reduce {ticker}{acct} by ~40% (sell ~${half_value:,.0f}, "
                            f"{half_shares:.1f} shares). Position is technically weak "
                            f"with building macro headwinds. Park proceeds in SGOV or BND."),
            "urgency":     "HIGH" if macro_triggers >= 2 else "MEDIUM",
            "account":     account,
            "trim_value":  half_value,
            "trim_shares": half_shares,
        }

    # ── Sharp momentum break (no macro context needed) ─────────────────
    if weekly_change <= _MOMENTUM_BREAK:
        cut_value  = round(position_value * 0.25, 2)
        cut_shares = round(cut_value / current_price, 2) if current_price > 0 else 0.0
        return {
            "ticker":      ticker,
            "signal":      "REDUCE",
            "reason":      f"Down {abs(weekly_change):.1f}% this week — sharp momentum break",
            "action":      (f"Cut {ticker}{acct} by 25% (sell ~${cut_value:,.0f}, "
                            f"{cut_shares:.1f} shares) if it fails to recover "
                            f"above last week's close in the first two sessions."),
            "urgency":     "MEDIUM",
            "account":     account,
            "trim_value":  cut_value,
            "trim_shares": cut_shares,
        }

    # ── Strong gain near 52-week high (profit-taking) ──────────────────
    if weekly_change >= _TRIM_WEEKLY_GAIN and drawdown >= _TRIM_NEAR_HIGH:
        trim_value  = round(position_value * 0.225, 2)
        trim_shares = round(trim_value / current_price, 2) if current_price > 0 else 0.0
        return {
            "ticker":      ticker,
            "signal":      "TRIM",
            "reason":      (f"Up {weekly_change:.1f}% this week, "
                            f"{abs(drawdown):.1f}% below 52-week high"),
            "action":      (f"Take partial profits on {ticker}{acct} — sell ~${trim_value:,.0f} "
                            f"({trim_shares:.1f} shares, ~22% of position). "
                            f"Strong weekly move near 52-week high often precedes a pullback."),
            "urgency":     "LOW",
            "account":     account,
            "trim_value":  trim_value,
            "trim_shares": trim_shares,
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


def _get_holding_info(ticker: str, profile: dict) -> tuple:
    """Returns (estimated_value, account_name) for the given ticker."""
    for h in profile.get("existing_holdings", []):
        # Match explicit ticker field
        if h.get("ticker") == ticker:
            return float(h.get("estimated_value") or 0), h.get("account") or ticker
        # Match account field that IS the ticker (e.g. account="NVDA" from older imports)
        if h.get("account", "").upper() == ticker:
            return float(h.get("estimated_value") or 0), ticker
        for p in h.get("positions", []):
            if p.get("ticker") == ticker:
                return float(p.get("estimated_value") or 0), h.get("account") or ticker
    return 0.0, ""

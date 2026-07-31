"""
signals/watch.py — "Watch Tomorrow" condition evaluator.
Identifies signals and thresholds approaching that warrant attention
at the next market open.
"""
from __future__ import annotations
import logging
from datetime import date, timedelta
from typing import Optional

from data import market

logger = logging.getLogger(__name__)

_URGENCY_RANK = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}


def evaluate_watch_conditions(config: dict,
                               macro_snapshot: Optional[dict] = None) -> list[dict]:
    """
    Returns a list of "watch tomorrow" condition dicts sorted by urgency.

    Each item:
        subject   str        — ticker symbol or descriptive label
        condition str        — short headline
        detail    str        — specific numbers and what to look for
        urgency   str        — "HIGH" | "MEDIUM" | "LOW"
    """
    conditions = []
    conditions += _check_dip_tier_proximity(config)
    conditions += _check_ticker_moves(config)
    conditions += _check_macro_thresholds(config, macro_snapshot)

    conditions.sort(key=lambda c: _URGENCY_RANK.get(c["urgency"], 3))
    return conditions


# ── Private helpers ────────────────────────────────────────────────────────────

def _check_dip_tier_proximity(config: dict) -> list[dict]:
    """Flag when the S&P 500 weekly drop is within 0.5% of the next dip tier."""
    results = []
    dip_tiers = sorted(
        [t for t in config.get("dip_tiers", []) if t.get("min_drop", 0) > 0],
        key=lambda t: t["min_drop"],
    )
    try:
        spy_change = market.get_spy_weekly_change()
    except Exception as e:
        logger.warning(f"watch: SPY fetch failed: {e}")
        return results

    drop = abs(spy_change) if spy_change < 0 else 0.0

    for tier in dip_tiers:
        min_drop = tier["min_drop"]
        gap = min_drop - drop
        if 0 < gap <= 0.5:
            results.append({
                "subject":   "S&P 500",
                "condition": f"Approaching {tier['label']} — deployment multiplier would become {tier['multiplier']}×",
                "detail":    (f"S&P 500 is down {drop:.2f}% this week. "
                              f"Only {gap:.2f}% more weakness triggers the '{tier['label']}' tier, "
                              f"raising your weekly deployment to {tier['multiplier']}× "
                              f"(${tier.get('deploy_amount', '?'):,}). "
                              f"Watch the open — any gap down could cross this threshold immediately."),
                "urgency":   "HIGH" if gap <= 0.2 else "MEDIUM",
            })
            break  # only report the nearest tier

    return results


def _check_ticker_moves(config: dict) -> list[dict]:
    """Flag plan-position tickers with sharp weekly moves."""
    results = []
    tickers = config.get("tickers", {}).get("plan_positions", [])
    if not tickers:
        return results

    try:
        market.get_current_prices(tickers)  # warm cache
    except Exception:
        pass

    for ticker in tickers:
        try:
            weekly = market.get_weekly_change(ticker)
        except Exception:
            continue

        if weekly <= -5.0:
            urgency = "HIGH" if weekly <= -8.0 else "MEDIUM"
            results.append({
                "subject":   ticker,
                "condition": f"Sharp weekly decline ({weekly:.1f}%) — watch for continuation or capitulation",
                "detail":    (f"{ticker} is down {abs(weekly):.1f}% this week. "
                              f"{'A second consecutive leg lower would be a REDUCE signal.' if weekly > -8 else 'This is already a sharp move — assess whether the thesis has changed.'} "
                              f"Watch the first 30 minutes at open for direction."),
                "urgency":   urgency,
            })
        elif weekly >= 8.0:
            results.append({
                "subject":   ticker,
                "condition": f"Strong weekly gain ({weekly:+.1f}%) — watch for profit-taking reversal",
                "detail":    (f"{ticker} is up {weekly:.1f}% this week. "
                              f"Strong moves of this size often see a mean-reversion pullback. "
                              f"If you are overweight, consider a partial trim at tomorrow's open "
                              f"if it opens flat or lower."),
                "urgency":   "LOW",
            })

    return results


def _check_macro_thresholds(config: dict,
                             macro_snapshot: Optional[dict]) -> list[dict]:
    """Flag macro indicators approaching their recession trigger thresholds."""
    results = []
    if not macro_snapshot:
        return results

    thresholds = config.get("recession_triggers", {})

    # ── Yield curve approaching or just crossed zero ────────────────────
    yc = macro_snapshot.get("yield_curve_spread")
    if yc is not None:
        if -0.15 <= yc < 0:
            results.append({
                "subject":   "Yield Curve",
                "condition": "Approaching uninversion — potential recession trigger imminent",
                "detail":    (f"The 10yr-2yr spread is {yc:+.2f}%. "
                              f"If it crosses zero after 60+ consecutive inverted days, "
                              f"a recession trigger fires. "
                              f"Watch the Treasury market at open for any spread movement."),
                "urgency":   "HIGH",
            })
        elif 0 < yc <= 0.15:
            results.append({
                "subject":   "Yield Curve",
                "condition": "Recently uninverted — recession trigger window active",
                "detail":    (f"Spread is {yc:+.2f}%. The curve has crossed back above zero. "
                              f"If the uninversion condition is confirmed (60+ days inverted prior), "
                              f"this is a live recession trigger. "
                              f"Check unemployment and drawdown signals for confluence."),
                "urgency":   "HIGH",
            })

    # ── Unemployment approaching trigger threshold ──────────────────────
    unemp        = macro_snapshot.get("unemployment_rate")
    unemp_thresh = thresholds.get("unemployment", {}).get("threshold", 4.8)
    if unemp is not None:
        gap = unemp_thresh - unemp
        if 0 < gap <= 0.3:
            results.append({
                "subject":   "Unemployment",
                "condition": f"Approaching recession threshold ({unemp_thresh}%)",
                "detail":    (f"Current unemployment rate is {unemp:.1f}%. "
                              f"The recession trigger fires at {unemp_thresh}% — "
                              f"only {gap:.1f}% away. "
                              f"Watch for the next monthly BLS release "
                              f"(first Friday of the month)."),
                "urgency":   "MEDIUM" if gap > 0.15 else "HIGH",
            })

    # ── S&P 500 drawdown approaching -20% ──────────────────────────────
    drawdown  = macro_snapshot.get("sp500_drawdown_pct")
    dd_thresh = thresholds.get("market_drawdown", {}).get("threshold_pct", -20.0)
    if drawdown is not None:
        gap = drawdown - dd_thresh   # both negative; gap > 0 means not yet triggered
        if 0 < gap <= 3.0:
            results.append({
                "subject":   "S&P 500 Drawdown",
                "condition": f"Approaching -20% recession trigger ({drawdown:.1f}% below 52-week high)",
                "detail":    (f"The S&P 500 is {drawdown:.1f}% below its 52-week high. "
                              f"The drawdown recession trigger fires at {dd_thresh:.0f}%. "
                              f"That is {gap:.1f}% away. "
                              f"A gap-down open could cross this threshold. "
                              f"If triggered, consider deploying your recession reserve per the plan."),
                "urgency":   "HIGH" if gap <= 1.5 else "MEDIUM",
            })

    return results

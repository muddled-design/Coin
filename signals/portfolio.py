"""
signals/portfolio.py — Track plan progress: weeks deployed, capital used.
"""
from datetime import date
from data.db import get_report_history, get_deployment_history


def calculate_current_week(config: dict) -> int:
    """
    Returns the current plan week number.
    Derived from start_date if set, otherwise falls back to config current_week.
    Skipped weeks do not pause the calendar — week number reflects elapsed time.
    """
    plan = config.get("plan", {})
    start_date_str = plan.get("start_date")
    total_weeks = plan.get("total_weeks", 36)

    if not start_date_str:
        return plan.get("current_week", 1)

    try:
        start = date.fromisoformat(str(start_date_str))
        today = date.today()
        if today < start:
            return 1
        week = (today - start).days // 7 + 1
        return min(week, total_weeks)
    except Exception:
        return plan.get("current_week", 1)


def get_plan_progress(config: dict) -> dict:
    """
    Returns plan progress summary using actual deployment log data.
    """
    plan = config.get("plan", {})
    total_weeks = plan.get("total_weeks", 36)
    current_week = calculate_current_week(config)
    weekly_base = plan.get("weekly_base_amount", 10000)
    total_plan_capital = plan.get("total_capital") or (weekly_base * total_weeks)

    # Actual deployed capital comes from the deployment log (what user confirmed)
    deploy_logs = get_deployment_history(limit=total_weeks)
    actually_deployed = sum(
        d.get("deployed_amount", 0) or 0
        for d in deploy_logs
        if d.get("deployed")
    )
    weeks_deployed = sum(1 for d in deploy_logs if d.get("deployed"))
    weeks_skipped = sum(1 for d in deploy_logs if not d.get("deployed") and d.get("week_number"))
    weeks_remaining = max(0, total_weeks - current_week)

    return {
        "current_week": current_week,
        "total_weeks": total_weeks,
        "weeks_deployed": weeks_deployed,
        "weeks_skipped": weeks_skipped,
        "weeks_remaining": weeks_remaining,
        "actually_deployed": actually_deployed,
        "total_plan_capital": total_plan_capital,
        "capital_remaining": max(0, total_plan_capital - actually_deployed),
        "pct_complete": round(actually_deployed / total_plan_capital * 100, 1) if total_plan_capital else 0,
        # Legacy key kept for compatibility
        "capital_deployed": actually_deployed,
        "weeks_completed": weeks_deployed,
    }


def get_position_deploy_amounts(deploy_total: float, allocations: dict, prices: dict) -> dict:
    """
    Given total deploy amount and allocation percentages and current prices,
    returns per-ticker dollar amounts and approximate shares.

    Returns: {ticker: {"pct": 0.20, "dollar_amount": 3000, "approx_shares": 12.1, "price": 248.50}}
    """
    result = {}
    for ticker, pct in allocations.items():
        if pct <= 0:
            continue
        dollar_amount = round(deploy_total * pct, 2)
        price = prices.get(ticker, 0)
        approx_shares = round(dollar_amount / price, 4) if price > 0 else 0
        result[ticker] = {
            "pct": pct,
            "dollar_amount": dollar_amount,
            "approx_shares": approx_shares,
            "price": price,
        }
    return result

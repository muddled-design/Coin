"""
reports/weekly.py — Assembles the full Monday morning action report.
Orchestrates all data fetching, signal analysis, and report generation.
"""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from data import market, macro, news, db
from signals import dip_trigger, recession, portfolio
from signals.portfolio import calculate_current_week
from ai import analyzer

logger = logging.getLogger(__name__)


def generate_weekly_report(config: dict) -> dict:
    """
    Orchestrates all data fetching and analysis. Returns full report dict.
    Called every Monday at the configured time.
    """
    logger.info("Generating weekly report...")
    now = datetime.now(timezone.utc)
    api_keys = config.get("api_keys", {})
    current_week = calculate_current_week(config)
    fred_key = api_keys.get("fred", "")
    benchmark = config.get("tickers", {}).get("benchmark", "^GSPC")

    spy_change = market.get_spy_weekly_change()
    dip_info = dip_trigger.calculate_dip_tier(spy_change, config)

    all_tickers = market.get_all_tickers(config)
    prices = market.get_current_prices(all_tickers)
    try:
        db.save_price_snapshots(prices)
    except Exception as e:
        logger.warning(f"Failed to save price snapshots: {e}")

    # Fetch independent macro signals in parallel
    unemployment_rate, unemp_date = 0.0, "unknown"
    yield_spread, rate_10yr, rate_2yr = 0.0, 0.0, 0.0
    uninverted = False
    drawdown = 0.0

    def _fetch_unemployment():
        return ("unemployment", macro.get_unemployment_rate(fred_key))

    def _fetch_yield_spread():
        return ("yield_spread", macro.get_yield_curve_spread(fred_key))

    def _fetch_uninversion():
        return ("uninverted", macro.check_yield_curve_uninversion(fred_key))

    def _fetch_drawdown():
        return ("drawdown", market.get_drawdown_from_52w_high(benchmark))

    with ThreadPoolExecutor(max_workers=4) as executor:
        futures = {
            executor.submit(_fetch_unemployment),
            executor.submit(_fetch_yield_spread),
            executor.submit(_fetch_uninversion),
            executor.submit(_fetch_drawdown),
        }
        for future in as_completed(futures):
            try:
                key, value = future.result()
                if key == "unemployment":
                    unemployment_rate, unemp_date = value
                elif key == "yield_spread":
                    yield_spread, rate_10yr, rate_2yr = value
                elif key == "uninverted":
                    uninverted = value
                elif key == "drawdown":
                    drawdown = value
            except Exception as e:
                logger.error(f"Macro fetch failed: {e}")

    recession_status = recession.evaluate_recession_triggers(
        unemployment_rate=unemployment_rate,
        yield_curve_uninverted=uninverted,
        drawdown_pct=drawdown,
        config=config,
    )

    try:
        db.save_macro_snapshot(unemployment_rate, yield_spread, drawdown)
    except Exception as e:
        logger.warning(f"Failed to save macro snapshot: {e}")

    ai_provider = config.get("ai_provider", "anthropic")
    ai_key = api_keys.get(ai_provider, "") or api_keys.get("anthropic", "")

    headlines = news.get_all_headlines(config)
    news_summary = analyzer.summarize_news(headlines, ai_key, provider=ai_provider)

    ai_score = analyzer.score_signals(
        weekly_drop=spy_change,
        unemployment=unemployment_rate,
        yield_curve_spread=yield_spread,
        drawdown_from_high=drawdown,
        news_summary=news_summary,
        api_key=ai_key,
        config=config,
        provider=ai_provider,
    )

    current_phase = dip_trigger.get_current_phase(current_week, config)
    allocations = dip_trigger.get_phase_allocations(current_week, config)
    deploy_total = dip_info["deploy_amount"]
    plan_tickers = config.get("tickers", {}).get("plan_positions", [])
    plan_prices = {t: prices.get(t, 0) for t in plan_tickers}
    positions = portfolio.get_position_deploy_amounts(deploy_total, allocations, plan_prices)

    report = {
        "generated_at": now.isoformat(),
        "week_number": current_week,
        "phase": current_phase,
        "market": {
            "sp500_weekly_change": spy_change,
            "dip_tier": dip_info["label"],
            "multiplier": dip_info["multiplier"],
            "base_amount": dip_info["base_amount"],
            "deploy_amount": deploy_total,
        },
        "macro": {
            "unemployment": unemployment_rate,
            "unemployment_date": unemp_date,
            "yield_curve_spread": yield_spread,
            "rate_10yr": rate_10yr,
            "rate_2yr": rate_2yr,
            "sp500_drawdown_from_high": drawdown,
            "triggers_firing": recession_status["triggers_firing"],
            "trigger_detail": recession_status["trigger_detail"],
        },
        "reserve": {
            "action": recession_status["reserve_action"],
            "message": recession_status["reserve_message"],
            "alert_level": recession_status["alert_level"],
        },
        "positions": positions,
        "news_summary": news_summary,
        "headlines": headlines[:10],
        "risk_level": ai_score.get("risk_level", "MEDIUM"),
        "action": ai_score.get("action", ""),
        "reasoning": ai_score.get("reasoning", ""),
        "alert_level": recession_status["alert_level"],
    }

    try:
        db.save_weekly_report(report)
        db.save_alert(
            alert_type="WEEKLY_REPORT",
            severity=recession_status["alert_level"],
            title=f"Week {current_week} Report — {dip_info['label']}",
            message=ai_score.get("action", ""),
        )
    except Exception as e:
        logger.error(f"Failed to save weekly report to DB: {e}")

    logger.info(f"Weekly report generated: {dip_info['label']}, risk={report['risk_level']}")
    return report


def format_report_for_notification(report: dict) -> tuple[str, str]:
    """Returns (title, body) for the macOS notification."""
    week = report.get("week_number", "?")
    deploy = report.get("market", {}).get("deploy_amount", 0)
    dip_tier = report.get("market", {}).get("dip_tier", "")
    risk = report.get("risk_level", "")

    title = f"Week {week} Action — {risk} Risk"
    body = f"Deploy ${deploy:,.0f} ({dip_tier}). {report.get('action', '')}"
    return title, body[:200]


def format_report_for_display(report: dict) -> str:
    """Returns a clean text version for logging."""
    lines = [
        f"=== WEEK {report.get('week_number')} INVESTMENT REPORT ===",
        f"Generated: {report.get('generated_at', '')}",
        f"Phase: {report.get('phase', '')}",
        "",
        "MARKET",
        f"  S&P 500 weekly: {report.get('market', {}).get('sp500_weekly_change', 0):.2f}%",
        f"  Dip tier: {report.get('market', {}).get('dip_tier', '')} ({report.get('market', {}).get('multiplier', 1)}×)",
        f"  Deploy this week: ${report.get('market', {}).get('deploy_amount', 0):,.0f}",
        "",
        "MACRO",
        f"  Unemployment: {report.get('macro', {}).get('unemployment', 0):.1f}%",
        f"  Yield curve: {report.get('macro', {}).get('yield_curve_spread', 0):.2f}%",
        f"  S&P drawdown from high: {report.get('macro', {}).get('sp500_drawdown_from_high', 0):.2f}%",
        f"  Recession triggers: {report.get('macro', {}).get('triggers_firing', 0)}/3",
        "",
        "RESERVE",
        f"  Action: {report.get('reserve', {}).get('action', '')}",
        f"  {report.get('reserve', {}).get('message', '')}",
        "",
        f"RISK LEVEL: {report.get('risk_level', '')}",
        "",
        "ACTION",
        f"  {report.get('action', '')}",
        "",
        "NEWS SUMMARY",
        f"  {report.get('news_summary', '')}",
    ]
    return "\n".join(lines)

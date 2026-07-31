"""
app/scheduler.py — Background job runner using schedule + threading.
Runs daily market checks and Monday morning reports without blocking the UI.
"""
import logging
import threading
import time
from datetime import datetime

import schedule

logger = logging.getLogger(__name__)

# Shared state — updated by scheduler, read by menubar
_shared_state: dict = {}
_state_lock = threading.Lock()

# Callback to notify menubar of state changes
_on_state_update = None


def set_state_update_callback(callback):
    global _on_state_update
    _on_state_update = callback


def get_shared_state() -> dict:
    with _state_lock:
        return dict(_shared_state)


def _update_state(updates: dict):
    with _state_lock:
        _shared_state.update(updates)
        state_snapshot = dict(_shared_state)  # snapshot under lock before releasing
    if _on_state_update:
        try:
            _on_state_update(state_snapshot)  # pass immutable snapshot, not live dict
        except Exception as e:
            logger.error(f"State update callback error: {e}")


def run_intraday_flash_check(config: dict) -> None:
    """
    Runs every 30 minutes during market hours (Mon–Fri, 09:30–16:00).
    If the S&P 500 weekly drop hits the flash crash tier (≥6%), re-runs
    the full weekly report and sends a critical notification.
    Only fires once per day to avoid notification spam.
    """
    now = datetime.now()
    # Skip weekends
    if now.weekday() >= 5:
        return
    # Skip outside market hours
    market_open = now.replace(hour=9, minute=30, second=0, microsecond=0)
    market_close = now.replace(hour=16, minute=0, second=0, microsecond=0)
    if not (market_open <= now <= market_close):
        return

    from data import market as mkt
    from signals.dip_trigger import calculate_dip_tier

    try:
        spy_change = mkt.get_spy_weekly_change()
    except Exception as e:
        logger.error(f"Flash check: could not fetch SPY change: {e}")
        return

    tier = calculate_dip_tier(spy_change, config)

    # Only act on flash crash tier (6%+ drop) and only once per calendar day
    if tier["label"] != "Flash crash":
        return

    last_flash = _shared_state.get("last_flash_report_date")
    today = now.strftime("%Y-%m-%d")
    if last_flash == today:
        return  # Already fired today

    logger.warning(f"FLASH CRASH detected: S&P weekly change = {spy_change:.2f}%. Re-running full report.")

    from reports.weekly import generate_weekly_report
    from app.notifier import send_notification, send_weekly_alert
    import yaml as _yaml
    _profile_path = Path(__file__).parent.parent / "profile.yaml"
    _profile = _yaml.safe_load(_profile_path.read_text()) if _profile_path.exists() else {}

    try:
        report = generate_weekly_report(config, _profile)
        send_weekly_alert(report)
        send_notification(
            "Flash Crash Alert",
            f"S&P 500 down {abs(spy_change):.1f}% this week. Deploy ${tier['deploy_amount']:,.0f} (2.5× flash crash tier). Check dashboard.",
            urgency="critical",
        )
        _update_state({
            "latest_report": report,
            "alert_level": "RED",
            "last_flash_report_date": today,
        })
        logger.info("Flash crash report sent.")
    except Exception as e:
        logger.error(f"Flash crash report failed: {e}")


def run_daily_check(config: dict) -> None:
    """
    Runs every weekday at 09:30 (market open):
    - Fetch all ticker prices → save to DB
    - Fetch latest macro data → check thresholds
    - If any signal crosses a threshold → send amber/red notification
    - Update shared state for menubar
    """
    # Skip weekends
    if datetime.now().weekday() >= 5:
        return

    logger.info("Running daily check...")

    from data import market, macro, db
    from signals import recession
    from app import notifier

    api_keys = config.get("api_keys", {})

    # Fetch prices
    all_tickers = (
        config.get("tickers", {}).get("plan_positions", []) +
        config.get("tickers", {}).get("existing_holdings", [])
    )
    try:
        prices = market.get_current_prices(all_tickers)
        for ticker, price in prices.items():
            db.save_price_snapshot(ticker, price)
    except Exception as e:
        logger.error(f"Daily price fetch failed: {e}")
        prices = {}

    # Fetch macro
    fred_key = api_keys.get("fred", "")
    try:
        unemployment_rate, _ = macro.get_unemployment_rate(fred_key)
        yield_spread, _, _ = macro.get_yield_curve_spread(fred_key)
        uninverted = macro.check_yield_curve_uninversion(fred_key)
    except Exception as e:
        logger.error(f"Daily macro fetch failed: {e}")
        unemployment_rate, yield_spread, uninverted = 0.0, 0.0, False

    benchmark = config.get("tickers", {}).get("benchmark", "^GSPC")
    try:
        drawdown = market.get_drawdown_from_52w_high(benchmark)
        spy_change = market.get_spy_weekly_change()
    except Exception as e:
        logger.error(f"Daily drawdown fetch failed: {e}")
        drawdown, spy_change = 0.0, 0.0

    # Save macro snapshot
    try:
        db.save_macro_snapshot(unemployment_rate, yield_spread, drawdown)
    except Exception as e:
        logger.warning(f"Failed to save macro snapshot: {e}")

    # Evaluate recession triggers
    recession_status = recession.evaluate_recession_triggers(
        unemployment_rate=unemployment_rate,
        yield_curve_uninverted=uninverted,
        drawdown_pct=drawdown,
        config=config,
    )

    alert_level = recession_status["alert_level"]
    triggers = recession_status["triggers_firing"]

    # Compute AI recession concern level and persist to profile
    try:
        from signals.recession_concern import compute_recession_concern, save_concern_to_profile
        concern = compute_recession_concern(recession_status, config, api_key="")
        save_concern_to_profile(concern)
        _update_state({"recession_concern": concern})
        logger.info(f"Recession concern computed: {concern['level']}")
    except Exception as e:
        logger.error(f"Recession concern computation failed: {e}")

    # Send notification if alert level is elevated
    if alert_level == "RED":
        notifier.send_recession_alert(triggers, recession_status["reserve_message"])
        db.save_alert(
            alert_type="RECESSION_TRIGGER",
            severity="RED",
            title=f"Recession Alert: {triggers}/3 Triggers Firing",
            message=recession_status["reserve_message"],
        )
    elif alert_level == "AMBER" and triggers > 0:
        notifier.send_notification(
            "Coin — Watch",
            f"{triggers}/3 recession trigger(s) active. Review dashboard.",
        )

    # Evaluate sell signals and notify on HIGH urgency
    try:
        from signals.sell import evaluate_sell_signals
        import yaml
        from pathlib import Path
        profile_path = Path(__file__).parent.parent / "profile.yaml"
        profile = yaml.safe_load(profile_path.read_text()) if profile_path.exists() else {}
        sell_signals = evaluate_sell_signals(config, profile, macro_triggers=triggers)
        high_sells = [s for s in sell_signals if s.get("urgency") == "HIGH"]
        if high_sells:
            notifier.send_sell_alert(high_sells)
            for s in high_sells:
                db.save_alert(
                    alert_type="SELL_SIGNAL",
                    severity="HIGH",
                    title=f"{s['signal']}: {s['ticker']}",
                    message=s["reason"],
                )
        _update_state({"sell_signals": sell_signals})
    except Exception as e:
        logger.error(f"Sell signal evaluation failed: {e}")

    # Update shared state
    _update_state({
        "alert_level": alert_level,
        "spy_weekly_change": spy_change,
        "unemployment": unemployment_rate,
        "yield_curve_spread": yield_spread,
        "drawdown": drawdown,
        "recession_triggers": triggers,
        "prices": prices,
        "last_daily_check": datetime.now().isoformat(),
    })

    logger.info(f"Daily check complete. Alert level: {alert_level}, triggers: {triggers}/3")


def run_eod_check(config: dict) -> None:
    """
    Runs every weekday at 15:30 (30 min before close):
    - Evaluates 'Watch Tomorrow' conditions (dip tier proximity, ticker moves, macro thresholds)
    - Sends a digest notification if any HIGH/MEDIUM conditions are found
    """
    if datetime.now().weekday() >= 5:
        return

    logger.info("Running end-of-day watch check...")

    from data import db, macro as macro_mod
    from signals.watch import evaluate_watch_conditions
    from app import notifier

    api_keys = config.get("api_keys", {})
    fred_key = api_keys.get("fred", "")

    macro_snapshot = None
    try:
        unemployment_rate, _ = macro_mod.get_unemployment_rate(fred_key)
        yield_spread, _, _ = macro_mod.get_yield_curve_spread(fred_key)
        from data import market as mkt
        benchmark = config.get("tickers", {}).get("benchmark", "^GSPC")
        drawdown = mkt.get_drawdown_from_52w_high(benchmark)
        macro_snapshot = {
            "unemployment_rate": unemployment_rate,
            "yield_curve_spread": yield_spread,
            "sp500_drawdown_pct": drawdown,
        }
    except Exception as e:
        logger.warning(f"EOD macro fetch failed, using DB fallback: {e}")
        try:
            macro_snapshot = db.get_latest_macro()
        except Exception:
            pass

    try:
        conditions = evaluate_watch_conditions(config, macro_snapshot)
        notifier.send_watch_tomorrow_alert(conditions)
        if conditions:
            top = conditions[0]
            db.save_alert(
                alert_type="WATCH_TOMORROW",
                severity=top["urgency"],
                title=f"Watch Tomorrow: {top['subject']}",
                message=top["condition"],
            )
        _update_state({"watch_conditions": conditions})
        logger.info(f"EOD check complete. {len(conditions)} watch condition(s).")
    except Exception as e:
        logger.error(f"EOD watch evaluation failed: {e}")


def run_weekly_report(config: dict) -> None:
    """
    Runs every Monday at 08:00:
    - Generate full weekly report
    - Send macOS notification
    - Update shared state
    """
    if datetime.now().weekday() != 0:  # Monday = 0
        return

    logger.info("Running weekly report...")

    from reports.weekly import generate_weekly_report
    from app.notifier import send_weekly_alert
    import yaml as _yaml
    from pathlib import Path as _Path
    _profile_path = _Path(__file__).parent.parent / "profile.yaml"
    _profile = _yaml.safe_load(_profile_path.read_text()) if _profile_path.exists() else {}

    try:
        report = generate_weekly_report(config, _profile)
        send_weekly_alert(report)
        _update_state({
            "latest_report": report,
            "alert_level": report.get("alert_level", "GREEN"),
            "last_weekly_report": datetime.now().isoformat(),
        })
        logger.info("Weekly report complete and notification sent.")
    except Exception as e:
        logger.error(f"Weekly report failed: {e}")


def start_scheduler(config: dict) -> None:
    """
    Starts the background scheduler thread.
    Runs run_daily_check() every weekday at 09:30.
    Runs run_weekly_report() every Monday at 08:00.
    Thread is daemonized so it dies with the main process.
    """
    daily_time = config.get("alerts", {}).get("daily_check_time", "09:30")
    weekly_time = config.get("alerts", {}).get("weekly_report_time", "08:00")

    schedule.every().monday.at(weekly_time).do(run_weekly_report, config=config)
    schedule.every().tuesday.at(daily_time).do(run_daily_check, config=config)
    schedule.every().wednesday.at(daily_time).do(run_daily_check, config=config)
    schedule.every().thursday.at(daily_time).do(run_daily_check, config=config)
    schedule.every().friday.at(daily_time).do(run_daily_check, config=config)
    # Monday daily check runs after the weekly report
    schedule.every().monday.at("10:00").do(run_daily_check, config=config)

    # Intraday flash crash check — every 30 minutes during market hours
    schedule.every(30).minutes.do(run_intraday_flash_check, config=config)

    # End-of-day watch tomorrow digest — 30 min before close
    eod_time = config.get("alerts", {}).get("eod_check_time", "15:30")
    schedule.every().monday.at(eod_time).do(run_eod_check, config=config)
    schedule.every().tuesday.at(eod_time).do(run_eod_check, config=config)
    schedule.every().wednesday.at(eod_time).do(run_eod_check, config=config)
    schedule.every().thursday.at(eod_time).do(run_eod_check, config=config)
    schedule.every().friday.at(eod_time).do(run_eod_check, config=config)

    def run_loop():
        while True:
            schedule.run_pending()
            time.sleep(30)

    thread = threading.Thread(target=run_loop, name="Scheduler", daemon=True)
    thread.start()
    logger.info(f"Scheduler started. Daily check at {daily_time}, weekly report Mondays at {weekly_time}.")

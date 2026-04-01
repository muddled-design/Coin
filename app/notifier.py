"""
app/notifier.py — macOS native notifications via osascript.
"""
import logging
import subprocess

logger = logging.getLogger(__name__)


def send_notification(title: str, message: str, urgency: str = "normal") -> None:
    """
    Sends a macOS notification using osascript.
    urgency: "normal" | "critical" (critical plays sound regardless of DND)
    """
    # Escape quotes to prevent command injection
    safe_title = title.replace('"', '\\"').replace("'", "\\'")
    safe_message = message.replace('"', '\\"').replace("'", "\\'")

    script = f'display notification "{safe_message}" with title "{safe_title}"'
    if urgency == "critical":
        script += ' sound name "Sosumi"'

    try:
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            timeout=10,
        )
    except Exception as e:
        logger.error(f"Failed to send macOS notification: {e}")


def send_weekly_alert(report: dict) -> None:
    """Formats and sends the Monday morning report notification."""
    from reports.weekly import format_report_for_notification
    title, body = format_report_for_notification(report)
    risk = report.get("risk_level", "LOW")
    urgency = "critical" if risk in ("HIGH", "CRITICAL") else "normal"
    send_notification(title, body, urgency=urgency)


def send_recession_alert(trigger_count: int, message: str) -> None:
    """Sends a critical notification when recession triggers fire."""
    title = f"Recession Alert: {trigger_count}/3 Triggers Firing"
    send_notification(title, message, urgency="critical")


def send_sell_alert(signals: list) -> None:
    """
    Sends a notification for HIGH urgency sell/reduce signals.
    Groups into a single notification summarising the most urgent action.
    """
    if not signals:
        return

    high = [s for s in signals if s.get("urgency") == "HIGH"]
    targets = high or signals  # fall back to all if none are HIGH

    first = targets[0]
    ticker = first["ticker"]
    action = first["signal"]  # SELL / REDUCE / TRIM

    if len(targets) == 1:
        title = f"Coin — {action}: {ticker}"
        body = first["reason"][:180]
    else:
        others = ", ".join(s["ticker"] for s in targets[1:3])
        title = f"Coin — {action}: {ticker} + {len(targets) - 1} more"
        body = f"{first['reason']}. Also watch: {others}."

    urgency = "critical" if action == "SELL" else "normal"
    send_notification(title, body, urgency=urgency)


def send_watch_tomorrow_alert(conditions: list) -> None:
    """
    Sends an end-of-day digest notification listing tomorrow's key watch items.
    Only fires if there is at least one HIGH or MEDIUM urgency condition.
    """
    if not conditions:
        return

    high = [c for c in conditions if c.get("urgency") in ("HIGH", "MEDIUM")]
    if not high:
        return

    subjects = ", ".join(c["subject"] for c in high[:3])
    extra = f" +{len(high) - 3} more" if len(high) > 3 else ""
    title = "Coin — Watch Tomorrow"
    body = f"{subjects}{extra}: {high[0]['condition']}"[:200]

    urgency = "critical" if any(c["urgency"] == "HIGH" for c in high) else "normal"
    send_notification(title, body, urgency=urgency)

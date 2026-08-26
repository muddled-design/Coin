"""
app/notifier.py — alerts via Telegram (the same bot Archon already messages
Mr. Wick through in Atlantis; see infrastructure/mcp/telegram there).

Runs on plain stdlib urllib — no dependency beyond what's already in
requirements.txt — since this needs to work headless on the VPS where
there's no display to raise a macOS notification.
"""
import json
import logging
import urllib.error
import urllib.request
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

_CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"
_TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


def _telegram_config() -> tuple[str, str] | None:
    try:
        config = yaml.safe_load(_CONFIG_PATH.read_text())
    except Exception as e:
        logger.error(f"Failed to load config.yaml for Telegram alert: {e}")
        return None

    tg = (config or {}).get("telegram", {})
    token, chat_id = tg.get("bot_token", ""), tg.get("chat_id", "")
    if not token or not chat_id or token.startswith("YOUR_"):
        return None
    return token, chat_id


def send_notification(title: str, message: str, urgency: str = "normal") -> None:
    """
    Sends a Telegram message prefixed "Coin — <title>" so it's distinguishable
    from Archon's own messages in the same chat.
    urgency: "normal" | "critical" (critical prepends a warning emoji)
    """
    creds = _telegram_config()
    if not creds:
        logger.warning("Telegram not configured — alert dropped: %s", title)
        return
    token, chat_id = creds

    prefix = "🔴 " if urgency == "critical" else ""
    text = f"{prefix}*Coin — {title}*\n{message}"

    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "Markdown",
    }).encode()

    req = urllib.request.Request(
        _TELEGRAM_API.format(token=token),
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read()
    except (urllib.error.URLError, TimeoutError) as e:
        logger.error(f"Failed to send Telegram alert: {e}")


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

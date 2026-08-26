"""
run.py — Headless scheduler daemon for Coin. Runs under systemd on the VPS
(coin-scheduler.service); the Streamlit dashboard runs as its own separate
service (coin-dashboard.service) rather than a subprocess of this one.
Run with: python run.py

On start:
1. Checks all required API keys in config.yaml
2. Creates SQLite database with schema
3. Runs an immediate data check
4. Runs the scheduler loop in the foreground (this blocks — systemd
   restarts the process if it ever exits)
"""
import logging
import sys
import threading
from pathlib import Path

import yaml

# ── Logging setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler("monitor.log"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("run")

PROJECT_ROOT = Path(__file__).parent
CONFIG_PATH = PROJECT_ROOT / "config.yaml"
DB_PATH = PROJECT_ROOT / "storage" / "monitor.db"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        logger.error(f"config.yaml not found at {CONFIG_PATH}. Copy config.yaml and fill in your API keys.")
        sys.exit(1)
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def validate_config(config: dict) -> bool:
    """Check for placeholder API keys and warn (but don't block — keys are optional)."""
    api_keys = config.get("api_keys", {})
    warnings = []

    if api_keys.get("fred", "") == "YOUR_FRED_API_KEY":
        warnings.append("FRED API key not set — macro data (unemployment, yield curve) will be unavailable.")
    if api_keys.get("news_api", "") == "YOUR_NEWSAPI_KEY":
        warnings.append("NewsAPI key not set — only RSS feeds will be used for news.")

    for w in warnings:
        logger.warning(w)

    return True  # App runs without API keys; features degrade gracefully


def main():
    logger.info("=" * 60)
    logger.info("Coin starting...")
    logger.info("=" * 60)

    # 1. Load and validate config
    config = load_config()
    validate_config(config)
    logger.info("Config loaded.")

    # 2. Initialize database
    from data.db import init_db
    init_db(str(DB_PATH))
    logger.info("Database initialized.")

    # 3. Run one immediate data check to populate initial data.
    # run_daily_check skips weekends, so call the underlying fetch directly
    # so the dashboard has data on first launch regardless of day.
    logger.info("Running initial data check...")
    from reports.weekly import generate_weekly_report
    from pathlib import Path as _Path
    import yaml as _yaml
    _profile_path = _Path(__file__).parent / "profile.yaml"
    _profile = _yaml.safe_load(_profile_path.read_text()) if _profile_path.exists() else {}
    try:
        generate_weekly_report(config, _profile)
        logger.info("Initial data check complete.")
    except Exception as e:
        logger.error(f"Initial data check failed: {e}")

    # 4. Start scheduler background thread, then block the main thread in the
    # foreground so systemd sees this process stay up (coin-scheduler.service).
    # The dashboard reads the same SQLite DB from its own process/service
    # (coin-dashboard.service) — no in-process state sharing needed here.
    from app.scheduler import start_scheduler
    start_scheduler(config)
    logger.info("Scheduler running.")

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        logger.info("Coin stopped.")


if __name__ == "__main__":
    main()

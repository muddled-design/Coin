"""
run.py — Single entry point for Coin.
Run with: python run.py

On first run:
1. Checks all required API keys in config.yaml
2. Creates SQLite database with schema
3. Runs an immediate data check
4. Starts the background scheduler thread
5. Starts the Streamlit dashboard as a subprocess
6. Launches the rumps menubar app (this blocks — must be last)
"""
import logging
import subprocess
import sys
import time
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

    if api_keys.get("anthropic", "") == "YOUR_ANTHROPIC_KEY":
        warnings.append("Anthropic API key not set — AI summaries and signal scoring will use rule-based fallback.")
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

    # 4. Start scheduler background thread
    from app.scheduler import start_scheduler, set_state_update_callback
    start_scheduler(config)

    # 5. Start Streamlit dashboard as subprocess
    dashboard_path = PROJECT_ROOT / "app" / "dashboard.py"
    port = config.get("dashboard", {}).get("port", 8501)
    dashboard_proc = None
    try:
        dashboard_proc = subprocess.Popen(
            [sys.executable, "-m", "streamlit", "run", str(dashboard_path),
             "--server.port", str(port),
             "--server.headless", "true",
             "--server.fileWatcherType", "none"],
            cwd=str(PROJECT_ROOT),
        )
        logger.info(f"Dashboard launched at http://localhost:{port}")
        time.sleep(2)  # Give Streamlit a moment to start
        subprocess.Popen(["open", f"http://localhost:{port}"])
    except Exception as e:
        logger.error(f"Failed to start dashboard: {e}")

    # 6. Create and run rumps menubar app (blocks until Quit)
    from app.menubar import create_app

    menubar_app = create_app(config)

    # Wire scheduler state updates to menubar
    def on_state_update(state: dict):
        menubar_app.update_state(state)

    set_state_update_callback(on_state_update)

    # Pre-populate menubar from DB if we have a recent report
    from data.db import get_latest_report
    latest = get_latest_report()
    if latest:
        menubar_app.update_state({"latest_report": latest, "alert_level": latest.get("alert_level", "GREEN")})

    logger.info("Menubar app starting. The app will appear in your macOS menu bar.")

    try:
        menubar_app.run()
    finally:
        # Cleanup on exit
        if dashboard_proc and dashboard_proc.poll() is None:
            dashboard_proc.terminate()
        logger.info("Coin stopped.")


if __name__ == "__main__":
    main()

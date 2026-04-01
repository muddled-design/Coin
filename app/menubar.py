"""
app/menubar.py — macOS menubar app using rumps.
Shows green/amber/red status and provides quick access to the dashboard.
"""
import logging
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path

import rumps

logger = logging.getLogger(__name__)

ICONS = {
    "GREEN": "🟢",
    "AMBER": "🟡",
    "RED": "🔴",
}

DASHBOARD_PROCESS = None
DASHBOARD_LOCK = threading.Lock()


class InvestmentMonitorApp(rumps.App):
    def __init__(self, config: dict):
        self.config = config
        self.state: dict = {}
        self._state_lock = threading.Lock()

        super().__init__(
            name="Coin",
            title="🟢",
            quit_button=None,
        )

        # Store menu items as instance attributes to avoid stale string-key lookups
        self._item_summary = rumps.MenuItem("📊 Run Check Now to load data", callback=None)
        self._item_open = rumps.MenuItem("Open Dashboard", callback=self.open_dashboard)
        self._item_status_header = rumps.MenuItem("Market Status", callback=None)
        self._item_spy = rumps.MenuItem("  S&P 500 (Week): —", callback=None)
        self._item_unemp = rumps.MenuItem("  Unemployment: —", callback=None)
        self._item_yc = rumps.MenuItem("  Yield Curve: —", callback=None)
        self._item_triggers = rumps.MenuItem("  Recession Triggers: — of 3", callback=None)
        self._item_last_report = rumps.MenuItem("Last Report: —", callback=None)
        self._item_check = rumps.MenuItem("Run Check Now", callback=self.run_check_now)
        self._item_profile = rumps.MenuItem("Update Profile", callback=self.open_profile_page)
        self._item_quit = rumps.MenuItem("Quit", callback=self.quit_app)

        self.menu = [
            self._item_summary,
            None,
            self._item_open,
            None,
            self._item_status_header,
            self._item_spy,
            self._item_unemp,
            self._item_yc,
            self._item_triggers,
            None,
            self._item_last_report,
            self._item_check,
            self._item_profile,
            None,
            self._item_quit,
        ]

    def update_state(self, new_state: dict):
        with self._state_lock:
            self.state.update(new_state)
        self._refresh_menu()

    def _refresh_menu(self):
        with self._state_lock:
            state = dict(self.state)

        alert_level = state.get("alert_level", "GREEN")
        self.title = ICONS.get(alert_level, "🟢")

        report = state.get("latest_report", {})
        deploy = report.get("market", {}).get("deploy_amount", 0)
        dip_tier = report.get("market", {}).get("dip_tier", "—")
        multiplier = report.get("market", {}).get("multiplier", 1.0)

        if deploy:
            self._item_summary.title = f"📊 This Week: Deploy ${deploy:,.0f} ({multiplier}× — {dip_tier})"
        else:
            self._item_summary.title = "📊 Run Check Now to load data"

        spy = state.get("spy_weekly_change", 0)
        unemp = state.get("unemployment", 0)
        yc = state.get("yield_curve_spread", 0)
        triggers = state.get("recession_triggers", 0)

        self._item_spy.title = f"  S&P 500 (Week): {spy:+.2f}%"
        self._item_unemp.title = f"  Unemployment: {unemp:.1f}%"
        self._item_yc.title = f"  Yield Curve: {yc:+.2f}%"
        self._item_triggers.title = f"  Recession Triggers: {triggers} of 3"

        last_time = state.get("last_weekly_report", state.get("last_daily_check", ""))
        if last_time:
            try:
                dt = datetime.fromisoformat(last_time)
                self._item_last_report.title = f"Last Report: {dt.strftime('%a %b %-d, %H:%M')}"
            except Exception:
                pass

    @rumps.clicked("Open Dashboard")
    def open_dashboard(self, _):
        global DASHBOARD_PROCESS
        port = self.config.get("dashboard", {}).get("port", 8501)
        with DASHBOARD_LOCK:
            if DASHBOARD_PROCESS is None or DASHBOARD_PROCESS.poll() is not None:
                project_root = Path(__file__).parent.parent
                dashboard_path = project_root / "app" / "dashboard.py"
                try:
                    DASHBOARD_PROCESS = subprocess.Popen(
                        [sys.executable, "-m", "streamlit", "run", str(dashboard_path),
                         "--server.port", str(port), "--server.headless", "true"],
                        cwd=str(project_root),
                    )
                    logger.info(f"Dashboard launched on port {port}")
                except Exception as e:
                    logger.error(f"Failed to launch dashboard: {e}")
                    rumps.alert("Dashboard Error", f"Could not start dashboard: {e}")
        subprocess.Popen(["open", f"http://localhost:{port}"])

    @rumps.clicked("Run Check Now")
    def run_check_now(self, _):
        def _run():
            from app.scheduler import run_daily_check
            run_daily_check(self.config)
        threading.Thread(target=_run, daemon=True).start()

    @rumps.clicked("Update Profile")
    def open_profile_page(self, _):
        port = self.config.get("dashboard", {}).get("port", 8501)
        # Open dashboard and let user navigate to the profile page from the sidebar
        subprocess.Popen(["open", f"http://localhost:{port}"])

    @rumps.clicked("Quit")
    def quit_app(self, _):
        global DASHBOARD_PROCESS
        with DASHBOARD_LOCK:
            if DASHBOARD_PROCESS and DASHBOARD_PROCESS.poll() is None:
                DASHBOARD_PROCESS.terminate()
        rumps.quit_application()


def create_app(config: dict) -> InvestmentMonitorApp:
    return InvestmentMonitorApp(config)

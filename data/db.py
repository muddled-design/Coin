"""
data/db.py — SQLite storage for all historical data, alerts, and reports.
"""
from __future__ import annotations
import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


class _Encoder(json.JSONEncoder):
    """Handles numpy int64/float64 and similar non-serializable types."""
    def default(self, obj):
        try:
            return int(obj)
        except (TypeError, ValueError):
            pass
        try:
            return float(obj)
        except (TypeError, ValueError):
            pass
        return super().default(obj)

_DB_PATH: str = ""
_conn: Optional[sqlite3.Connection] = None


def _get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        raise RuntimeError("Database not initialized. Call init_db() first.")
    return _conn


def init_db(db_path: str) -> None:
    """Create the database and all tables if they don't exist."""
    global _conn, _DB_PATH
    _DB_PATH = db_path
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    _conn = sqlite3.connect(db_path, check_same_thread=False)
    _conn.row_factory = sqlite3.Row

    _conn.executescript("""
        CREATE TABLE IF NOT EXISTS price_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            price REAL NOT NULL,
            captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS weekly_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            week_number INTEGER,
            report_date DATE,
            sp500_weekly_change REAL,
            dip_tier TEXT,
            multiplier REAL,
            deploy_amount REAL,
            recession_triggers_count INTEGER,
            reserve_action TEXT,
            risk_level TEXT,
            action_text TEXT,
            news_summary TEXT,
            full_report_json TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS macro_snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            unemployment_rate REAL,
            yield_curve_spread REAL,
            sp500_drawdown_pct REAL,
            captured_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            alert_type TEXT,
            severity TEXT,
            title TEXT,
            message TEXT,
            acknowledged INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS deployment_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            week_number INTEGER,
            report_date DATE,
            recommended_amount REAL,
            deployed_amount REAL,
            deployed INTEGER DEFAULT 0,
            notes TEXT,
            logged_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    _conn.commit()
    logger.info(f"Database initialized at {db_path}")


def save_price_snapshot(ticker: str, price: float) -> None:
    conn = _get_conn()
    conn.execute("INSERT INTO price_snapshots (ticker, price) VALUES (?, ?)", (ticker, price))
    conn.commit()


def save_price_snapshots(prices: dict) -> None:
    """Batch insert all prices in a single transaction."""
    if not prices:
        return
    conn = _get_conn()
    conn.executemany(
        "INSERT INTO price_snapshots (ticker, price) VALUES (?, ?)",
        prices.items(),
    )
    conn.commit()


def save_weekly_report(report: dict) -> None:
    conn = _get_conn()
    conn.execute("""
        INSERT INTO weekly_reports (
            week_number, report_date, sp500_weekly_change, dip_tier,
            multiplier, deploy_amount, recession_triggers_count,
            reserve_action, risk_level, action_text, news_summary, full_report_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        report.get("week_number"),
        report.get("generated_at", datetime.now().isoformat())[:10],
        report.get("market", {}).get("sp500_weekly_change"),
        report.get("market", {}).get("dip_tier"),
        report.get("market", {}).get("multiplier"),
        report.get("market", {}).get("deploy_amount"),
        report.get("macro", {}).get("triggers_firing"),
        report.get("reserve", {}).get("action"),
        report.get("risk_level"),
        report.get("action"),
        report.get("news_summary"),
        json.dumps(report, cls=_Encoder),
    ))
    conn.commit()


def save_macro_snapshot(unemployment: float, yield_spread: float, drawdown: float) -> None:
    conn = _get_conn()
    conn.execute(
        "INSERT INTO macro_snapshots (unemployment_rate, yield_curve_spread, sp500_drawdown_pct) VALUES (?, ?, ?)",
        (unemployment, yield_spread, drawdown)
    )
    conn.commit()


def save_alert(alert_type: str, severity: str, title: str, message: str) -> None:
    conn = _get_conn()
    conn.execute(
        "INSERT INTO alerts (alert_type, severity, title, message) VALUES (?, ?, ?, ?)",
        (alert_type, severity, title, message)
    )
    conn.commit()


def get_latest_report() -> Optional[dict]:
    conn = _get_conn()
    row = conn.execute(
        "SELECT full_report_json, created_at FROM weekly_reports ORDER BY created_at DESC LIMIT 1"
    ).fetchone()
    if row and row[0]:
        data = json.loads(row[0])
        data["_db_created_at"] = row[1]  # UTC timestamp of DB write
        return data
    return None


def get_report_history(limit: int = 12) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM weekly_reports ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_alert_history(limit: int = 20) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM alerts ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]


def get_price_history_from_db(ticker: str, days: int = 90) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute("""
        SELECT ticker, price, captured_at FROM price_snapshots
        WHERE ticker = ?
          AND captured_at >= datetime('now', ? || ' days')
        ORDER BY captured_at ASC
    """, (ticker, f"-{days}")).fetchall()
    return [dict(r) for r in rows]


def get_latest_macro() -> Optional[dict]:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM macro_snapshots ORDER BY captured_at DESC LIMIT 1"
    ).fetchone()
    return dict(row) if row else None


def save_deployment_log(
    week_number: int,
    report_date: str,
    recommended_amount: float,
    deployed_amount: float,
    deployed: bool,
    notes: str,
) -> None:
    conn = _get_conn()
    # Upsert — one log entry per week
    conn.execute(
        """
        INSERT INTO deployment_log (week_number, report_date, recommended_amount, deployed_amount, deployed, notes)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT DO NOTHING
        """,
        (week_number, report_date, recommended_amount, deployed_amount, int(deployed), notes),
    )
    if conn.execute("SELECT changes()").fetchone()[0] == 0:
        # Row already exists — update it
        conn.execute(
            """
            UPDATE deployment_log
            SET recommended_amount=?, deployed_amount=?, deployed=?, notes=?, logged_at=CURRENT_TIMESTAMP
            WHERE week_number=?
            """,
            (recommended_amount, deployed_amount, int(deployed), notes, week_number),
        )
    conn.commit()


def get_deployment_for_week(week_number: int) -> Optional[dict]:
    conn = _get_conn()
    row = conn.execute(
        "SELECT * FROM deployment_log WHERE week_number=? ORDER BY logged_at DESC LIMIT 1",
        (week_number,),
    ).fetchone()
    return dict(row) if row else None


def get_deployment_history(limit: int = 36) -> list[dict]:
    conn = _get_conn()
    rows = conn.execute(
        "SELECT * FROM deployment_log ORDER BY week_number DESC LIMIT ?", (limit,)
    ).fetchall()
    return [dict(r) for r in rows]

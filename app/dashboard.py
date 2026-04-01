"""
app/dashboard.py — Streamlit local web dashboard.
Run as a subprocess from the menubar app. Reads all data from SQLite.
Never calls external APIs directly — the scheduler handles that.
"""
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
import streamlit as st
import streamlit.components.v1
import yaml

from data import db, market, macro
from signals import adaptive

st.set_page_config(
    page_title="Coin",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Constants ──────────────────────────────────────────────────────────────────
CONFIG_PATH = PROJECT_ROOT / "config.yaml"
PROFILE_PATH = PROJECT_ROOT / "profile.yaml"
DB_PATH = PROJECT_ROOT / "storage" / "monitor.db"

TIER_COLORS = {
    "Normal week": "#22c55e",
    "Minor dip":   "#f59e0b",
    "Real pullback":"#f97316",
    "Flash crash": "#ef4444",
    "UNKNOWN":     "#6b7280",
}
RISK_COLORS = {
    "LOW": "#22c55e", "MEDIUM": "#f59e0b",
    "HIGH": "#ef4444", "CRITICAL": "#7f1d1d", "UNKNOWN": "#6b7280",
}
ALERT_COLORS = {"GREEN": "#22c55e", "AMBER": "#f59e0b", "RED": "#ef4444"}
RESERVE_LABELS = {
    "HOLD":        "Hold — no triggers firing",
    "DEPLOY_HALF": "Deploy half your recession reserve",
    "DEPLOY_FULL": "Deploy your full recession reserve",
}
NAV_PAGES = ["This Week", "Market Signals", "Plan Overview", "News", "Settings"]


# ── Design system — single CSS injection ──────────────────────────────────────
st.markdown("""
<style>
/* ── Base ─────────────────────────────────────────────────────────────────── */
html, body, [class*="css"] {
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif !important;
}
.block-container {
    padding-top: 2rem !important;
    padding-bottom: 4rem !important;
    max-width: 1140px !important;
}
h1 { font-size: 24px !important; font-weight: 700 !important; letter-spacing: -0.4px !important; margin-bottom: 4px !important; }
h2 { font-size: 18px !important; font-weight: 600 !important; letter-spacing: -0.2px !important; }
h3 { font-size: 15px !important; font-weight: 600 !important; }

/* ── Sidebar ──────────────────────────────────────────────────────────────── */
section[data-testid="stSidebar"] {
    background: #0b0e1a !important;
    border-right: 1px solid rgba(255,255,255,0.05) !important;
}

/* ── Sidebar nav (radio → nav links) ─────────────────────────────────────── */
section[data-testid="stSidebar"] [data-testid="stRadio"] > label { display: none !important; }
section[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] { gap: 2px !important; }
section[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] > label {
    display: flex !important; align-items: center;
    width: 100% !important; padding: 10px 14px !important;
    border-radius: 8px !important; font-size: 14px !important;
    cursor: pointer !important; transition: all 0.15s !important;
    margin: 0 !important; letter-spacing: 0.01em !important;
    color: rgba(255,255,255,0.65) !important;
}
section[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] > label:hover {
    background: rgba(255,255,255,0.06) !important;
    color: rgba(255,255,255,0.9) !important;
}
section[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] > label:has(input:checked) {
    background: rgba(99,102,241,0.18) !important;
    color: #a5b4fc !important; font-weight: 600 !important;
}
section[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] > label > div:first-child {
    display: none !important;
}

/* ── Metrics ──────────────────────────────────────────────────────────────── */
[data-testid="stMetric"] {
    background: rgba(255,255,255,0.025) !important;
    border: 1px solid rgba(255,255,255,0.07) !important;
    border-radius: 12px !important; padding: 16px 20px !important;
    transition: border-color 0.2s !important;
}
[data-testid="stMetric"]:hover { border-color: rgba(99,102,241,0.3) !important; }
[data-testid="stMetricLabel"] p {
    font-size: 10px !important; font-weight: 700 !important;
    letter-spacing: 0.9px !important; text-transform: uppercase !important;
    opacity: 0.4 !important;
}
[data-testid="stMetricValue"] {
    font-size: 22px !important; font-weight: 700 !important; letter-spacing: -0.3px !important;
}

/* ── Buttons ──────────────────────────────────────────────────────────────── */
.stButton > button {
    border-radius: 8px !important; font-weight: 600 !important;
    font-size: 13px !important; letter-spacing: 0.01em !important;
    transition: all 0.18s ease !important;
}
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #6366f1 0%, #8b5cf6 100%) !important;
    border: none !important;
    box-shadow: 0 4px 14px rgba(99,102,241,0.35) !important;
}
.stButton > button[kind="primary"]:hover {
    box-shadow: 0 6px 20px rgba(99,102,241,0.5) !important;
    transform: translateY(-1px) !important;
}
.stButton > button[kind="secondary"] {
    background: rgba(255,255,255,0.04) !important;
    border: 1px solid rgba(255,255,255,0.1) !important;
    color: rgba(255,255,255,0.75) !important;
}
.stButton > button[kind="secondary"]:hover {
    background: rgba(255,255,255,0.08) !important;
    color: rgba(255,255,255,0.95) !important;
}

/* ── Progress bar ─────────────────────────────────────────────────────────── */
[data-testid="stProgress"] > div {
    background: rgba(255,255,255,0.06) !important;
    border-radius: 99px !important; height: 6px !important;
}
[data-testid="stProgress"] > div > div {
    background: linear-gradient(90deg, #6366f1, #8b5cf6) !important;
    border-radius: 99px !important;
}

/* ── Expanders ────────────────────────────────────────────────────────────── */
[data-testid="stExpander"] {
    border: 1px solid rgba(255,255,255,0.07) !important;
    border-radius: 12px !important;
    background: rgba(255,255,255,0.02) !important;
    overflow: hidden !important;
}
[data-testid="stExpander"] summary { padding: 13px 16px !important; font-weight: 500 !important; }
[data-testid="stExpander"] summary:hover { background: rgba(255,255,255,0.03) !important; }

/* ── Forms ────────────────────────────────────────────────────────────────── */
[data-testid="stForm"] {
    background: rgba(255,255,255,0.02) !important;
    border: 1px solid rgba(255,255,255,0.07) !important;
    border-radius: 12px !important; padding: 20px !important;
}

/* ── DataFrames ───────────────────────────────────────────────────────────── */
[data-testid="stDataFrame"] { border-radius: 12px !important; overflow: hidden !important; }

/* ── Dividers ─────────────────────────────────────────────────────────────── */
hr { border-color: rgba(255,255,255,0.06) !important; margin: 1.5rem 0 !important; }

/* ── Custom HTML components ───────────────────────────────────────────────── */
.kpi-grid { display: grid; grid-template-columns: repeat(4,1fr); gap: 12px; margin-bottom: 20px; }
.kpi-card {
    background: rgba(255,255,255,0.025); border: 1px solid rgba(255,255,255,0.07);
    border-radius: 14px; padding: 18px 20px;
    transition: border-color 0.2s, background 0.2s;
}
.kpi-card:hover { background: rgba(255,255,255,0.04); border-color: rgba(99,102,241,0.3); }
.kpi-label { font-size: 10px; font-weight: 700; letter-spacing: 1px; text-transform: uppercase; opacity: 0.38; margin-bottom: 8px; }
.kpi-value { font-size: 26px; font-weight: 700; letter-spacing: -0.5px; line-height: 1; margin-bottom: 4px; }
.kpi-sub { font-size: 12px; opacity: 0.4; margin-top: 2px; }
.kpi-accent { color: #a5b4fc; }

.deploy-card {
    position: relative; overflow: hidden;
    border-radius: 18px; padding: 32px 36px; margin-bottom: 10px;
}
.deploy-card::after {
    content: ''; position: absolute; top: -60px; right: -40px;
    width: 280px; height: 280px; border-radius: 50%;
    background: radial-gradient(circle, rgba(99,102,241,0.14) 0%, transparent 68%);
    pointer-events: none;
}
.tier-badge {
    display: inline-flex; align-items: center;
    padding: 4px 12px; border-radius: 99px;
    font-size: 10px; font-weight: 800; letter-spacing: 1.2px;
    text-transform: uppercase; margin-bottom: 20px;
}
.deploy-amount { font-size: 54px; font-weight: 800; letter-spacing: -2px; margin: 0 0 10px 0; line-height: 1; }
.deploy-sub { font-size: 13px; opacity: 0.45; margin: 0; letter-spacing: 0.02em; }
.deploy-ts { font-size: 11px; opacity: 0.3; margin-top: 14px; }

.reserve-row {
    display: flex; align-items: flex-start; gap: 14px;
    padding: 16px 20px; border-radius: 12px; margin-top: 12px;
}
.reserve-label { font-weight: 600; font-size: 14px; margin-bottom: 3px; }
.reserve-sub { font-size: 12px; opacity: 0.45; line-height: 1.5; }

.trigger-card { padding: 20px 22px; border-radius: 14px; margin-bottom: 8px; }
.trigger-title { font-size: 10px; font-weight: 800; letter-spacing: 1px; text-transform: uppercase; opacity: 0.42; margin-bottom: 10px; }
.trigger-value { font-size: 34px; font-weight: 800; margin-bottom: 8px; letter-spacing: -1px; }
.trigger-status { font-size: 13px; line-height: 1.5; opacity: 0.8; }
.trigger-note { font-size: 11px; opacity: 0.35; margin-top: 10px; }

.signal-banner {
    display: flex; align-items: center; gap: 12px;
    padding: 14px 20px; border-radius: 12px;
    font-size: 14px; font-weight: 500; margin-bottom: 28px;
    letter-spacing: 0.01em;
}
.signal-dot { width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }

.log-status {
    display: flex; align-items: center; gap: 12px;
    padding: 14px 18px; border-radius: 12px;
    background: rgba(255,255,255,0.02); border: 1px solid rgba(255,255,255,0.06);
    margin-bottom: 12px;
}
.log-status-text { font-size: 14px; font-weight: 500; }
.log-status-sub { font-size: 12px; opacity: 0.45; margin-top: 2px; }

.section-label {
    font-size: 10px; font-weight: 800; letter-spacing: 1.2px;
    text-transform: uppercase; opacity: 0.35; margin-bottom: 10px;
}

/* ── Sell / Watch signal cards ─────────────────────────────────────────────── */
.signal-card {
    border-radius: 14px; padding: 18px 20px; margin-bottom: 10px;
    border-width: 1px; border-style: solid;
}
.signal-card-header {
    display: flex; align-items: center; gap: 10px; margin-bottom: 10px;
}
.signal-badge {
    font-size: 10px; font-weight: 800; letter-spacing: 1px;
    text-transform: uppercase; padding: 3px 10px; border-radius: 99px;
}
.signal-card-ticker { font-size: 18px; font-weight: 700; letter-spacing: -0.3px; }
.signal-card-reason { font-size: 13px; opacity: 0.65; margin-bottom: 10px; line-height: 1.5; }
.signal-card-action {
    font-size: 12px; line-height: 1.6; padding: 10px 14px;
    border-radius: 8px; background: rgba(0,0,0,0.25);
}
.signal-meta { font-size: 11px; opacity: 0.35; margin-top: 10px; }

.watch-item {
    border-radius: 12px; padding: 14px 18px; margin-bottom: 8px;
    border-width: 1px; border-style: solid;
}
.watch-subject { font-size: 13px; font-weight: 700; margin-bottom: 3px; }
.watch-condition { font-size: 13px; opacity: 0.75; line-height: 1.5; }
.watch-detail {
    font-size: 12px; opacity: 0.5; margin-top: 8px; line-height: 1.6;
    padding-top: 8px; border-top: 1px solid rgba(255,255,255,0.06);
}
</style>
""", unsafe_allow_html=True)


# ── Helpers ───────────────────────────────────────────────────────────────────
def _alert_color(level: str) -> str:
    return ALERT_COLORS.get(level, "#6b7280")


def _relative_time(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
        if dt.tzinfo is None:
            # Naive datetime — treat as local time, compare against local now
            now = datetime.now()
        else:
            now = datetime.now(timezone.utc)
        delta = now - dt
        days = delta.days
        if days == 0:
            hours = delta.seconds // 3600
            return "Just now" if hours < 1 else f"{hours}h ago"
        if days == 1:
            return "Yesterday"
        if days < 7:
            return f"{days}d ago"
        weeks = days // 7
        return f"{weeks}w ago"
    except Exception:
        return iso[:10] if iso else "—"


def _kpi(label: str, value: str, sub: str = "", accent: bool = False) -> str:
    val_class = 'kpi-value kpi-accent' if accent else 'kpi-value'
    sub_html = f'<div class="kpi-sub">{sub}</div>' if sub else ""
    return f"""<div class="kpi-card">
  <div class="kpi-label">{label}</div>
  <div class="{val_class}">{value}</div>
  {sub_html}
</div>"""


def _chart(fig: go.Figure, title: str = "") -> go.Figure:
    """Apply consistent dark chart theme."""
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color="rgba(255,255,255,0.6)"), x=0, y=0.98),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="-apple-system,BlinkMacSystemFont,'Inter',sans-serif",
                  color="rgba(255,255,255,0.55)", size=11),
        margin=dict(l=0, r=0, t=36, b=0),
        xaxis=dict(gridcolor="rgba(255,255,255,0.04)", showline=False,
                   tickfont=dict(size=11), zeroline=False),
        yaxis=dict(gridcolor="rgba(255,255,255,0.04)", showline=False,
                   tickfont=dict(size=11), zeroline=False),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(size=11),
                    orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        hoverlabel=dict(bgcolor="#1c2133", bordercolor="rgba(255,255,255,0.1)",
                        font=dict(size=12, family="-apple-system,sans-serif")),
    )
    return fig


# ── Data loaders ──────────────────────────────────────────────────────────────
@st.cache_resource
def _init_db():
    db.init_db(str(DB_PATH))


@st.cache_data(ttl=300)
def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return {}
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f) or {}


@st.cache_data(ttl=300)
def load_profile() -> dict:
    if PROFILE_PATH.exists():
        with open(PROFILE_PATH) as f:
            return yaml.safe_load(f) or {}
    return {}


@st.cache_data(ttl=300)
def get_latest_report():
    return db.get_latest_report()


@st.cache_data(ttl=300)
def get_macro_snapshot():
    return db.get_latest_macro()


@st.cache_data(ttl=300)
def get_report_history(limit: int) -> list:
    return db.get_report_history(limit=limit)


@st.cache_data(ttl=3600)
def get_yc_history(fred_key: str) -> pd.DataFrame:
    return macro.get_yield_curve_history(fred_key, days=365)


@st.cache_data(ttl=3600)
def get_price_history(ticker: str) -> pd.DataFrame:
    return market.get_price_history(ticker, period="1mo")


@st.cache_data(ttl=60)
def get_deployment_for_week(week_number: int):
    return db.get_deployment_for_week(week_number)


@st.cache_data(ttl=60)
def get_deployment_history(limit: int = 36) -> list:
    return db.get_deployment_history(limit=limit)


@st.cache_data(ttl=300)
def get_sell_signals(config_hash: str, macro_triggers: int) -> list:
    """Evaluate sell/reduce/trim signals. config_hash forces re-eval on config change."""
    from signals.sell import evaluate_sell_signals
    import yaml
    cfg = load_config()
    profile = load_profile()
    return evaluate_sell_signals(cfg, profile, macro_triggers=macro_triggers)


@st.cache_data(ttl=300)
def get_watch_conditions(config_hash: str) -> list:
    """Evaluate end-of-day watch conditions."""
    from signals.watch import evaluate_watch_conditions
    cfg = load_config()
    macro = get_macro_snapshot()
    return evaluate_watch_conditions(cfg, macro)


def _run_check_now(config: dict) -> dict:
    from reports.weekly import generate_weekly_report
    report = generate_weekly_report(config)
    st.cache_data.clear()
    return report


def _save_start_date(start_date) -> None:
    with open(CONFIG_PATH) as f:
        cfg = yaml.safe_load(f)
    cfg.setdefault("plan", {})["start_date"] = start_date.isoformat()
    with open(CONFIG_PATH, "w") as f:
        yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True)
    st.cache_data.clear()


def _get_start_date_str(config: dict):
    val = config.get("plan", {}).get("start_date")
    return str(val) if val else None


def _fmt_ts(ts_str: str) -> str:
    """Parse a UTC ISO/SQLite timestamp and return a precise local-time string."""
    if not ts_str:
        return ""
    try:
        dt = datetime.fromisoformat(ts_str.replace(" ", "T"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone().strftime("%-d %b %Y, %-I:%M:%S %p")
    except Exception:
        return ts_str[:19] if ts_str else ""


def _last_updated_bar(ts_str: str) -> None:
    fmt = _fmt_ts(ts_str)
    label = f"Last updated {fmt}" if fmt else "No data yet"
    st.markdown(
        f'<div style="font-size:12px;color:rgba(255,255,255,0.35);margin:-4px 0 16px 0;">{label}</div>',
        unsafe_allow_html=True,
    )


# ── Onboarding CSS ────────────────────────────────────────────────────────────
_OB_CSS = """<style>
section[data-testid="stSidebar"] { display: none !important; }
[data-testid="collapsedControl"]  { display: none !important; }
.block-container { max-width: 680px !important; padding-top: 2.5rem !important; }

.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #f43f5e 0%, #e11d48 100%) !important;
    border: none !important; box-shadow: 0 4px 14px rgba(244,63,94,0.35) !important;
    border-radius: 8px !important; font-weight: 600 !important;
    font-size: 14px !important; color: #fff !important;
    transition: all 0.18s ease !important;
}
.stButton > button[kind="primary"]:hover {
    box-shadow: 0 6px 22px rgba(244,63,94,0.50) !important;
    transform: translateY(-1px) !important;
}
.stButton > button[kind="primary"]:active {
    transform: translateY(0) !important;
    box-shadow: 0 2px 8px rgba(244,63,94,0.35) !important;
}
.stButton > button:not([kind="primary"]) {
    background: transparent !important;
    border: 1px solid rgba(255,255,255,0.08) !important;
    color: rgba(255,255,255,0.45) !important; font-size: 13px !important;
}
.stButton > button:not([kind="primary"]):hover {
    border-color: rgba(255,255,255,0.15) !important;
    color: rgba(255,255,255,0.7) !important;
}
[data-testid="stTextInput"] input:focus,
[data-testid="stNumberInput"] input:focus,
[data-testid="stTextArea"] textarea:focus {
    border-color: rgba(244,63,94,0.45) !important;
    box-shadow: 0 0 0 3px rgba(244,63,94,0.10) !important;
}
.ob-card {
    background: rgba(255,255,255,0.025); border: 1px solid rgba(255,255,255,0.07);
    border-radius: 16px; padding: 32px 36px; margin-bottom: 24px;
}
.tag-req {
    display: inline-block; font-size: 9px; font-weight: 700; letter-spacing: 1px;
    text-transform: uppercase; background: rgba(244,63,94,0.12); color: #fb7185;
    border: 1px solid rgba(244,63,94,0.25); border-radius: 4px;
    padding: 2px 6px; margin-left: 8px; vertical-align: middle;
}
.tag-opt {
    display: inline-block; font-size: 9px; font-weight: 700; letter-spacing: 1px;
    text-transform: uppercase; background: rgba(255,255,255,0.04);
    color: rgba(255,255,255,0.3); border: 1px solid rgba(255,255,255,0.08);
    border-radius: 4px; padding: 2px 6px; margin-left: 8px; vertical-align: middle;
}
.field-hint { font-size: 12px; color: rgba(255,255,255,0.35); margin: 2px 0 16px 0; }
.field-hint a { color: #fb7185 !important; text-decoration: none;
    border-bottom: 1px solid rgba(251,113,133,0.3); }
.field-hint a:hover { border-bottom-color: rgba(251,113,133,0.8); }
.review-section-label {
    font-size: 10px; font-weight: 700; letter-spacing: 0.8px; text-transform: uppercase;
    color: rgba(255,255,255,0.25); margin: 20px 0 8px 0;
}
.review-section-label:first-child { margin-top: 0; }
.review-table { width: 100%; border-collapse: collapse; }
.review-table tr { border-bottom: 1px solid rgba(255,255,255,0.05); }
.review-table tr:last-child { border-bottom: none; }
.review-table td { padding: 10px 0; font-size: 13px; }
.review-table td:first-child {
    color: rgba(255,255,255,0.38); font-size: 10px; font-weight: 700;
    letter-spacing: 0.8px; text-transform: uppercase; width: 42%;
}
.review-table td:last-child { color: rgba(255,255,255,0.9); font-weight: 500; }
.ticker-pill {
    display: inline-block; background: rgba(244,63,94,0.10);
    border: 1px solid rgba(244,63,94,0.25); border-radius: 6px;
    padding: 3px 10px; font-size: 12px; font-weight: 600;
    color: #fb7185; margin: 3px 3px;
}
div[data-testid="stRadio"] > div { gap: 8px !important; }
div[data-testid="stRadio"] > div > label {
    background: rgba(255,255,255,0.03) !important;
    border: 1px solid rgba(255,255,255,0.08) !important;
    border-radius: 8px !important; padding: 10px 16px !important;
    cursor: pointer !important; flex: 1 !important;
    text-align: center !important; transition: all 0.15s !important; font-size: 13px !important;
}
div[data-testid="stRadio"] > div > label:hover {
    border-color: rgba(244,63,94,0.3) !important;
    background: rgba(244,63,94,0.06) !important;
}
div[data-testid="stRadio"] > div > label:has(input:checked) {
    background: rgba(244,63,94,0.12) !important;
    border-color: rgba(244,63,94,0.4) !important; color: #fb7185 !important;
}
div[data-testid="stRadio"] > div > label > div:first-child { display: none !important; }
.step-track {
    display: flex; align-items: center; justify-content: center;
    margin: 0 auto 40px auto; max-width: 520px; padding: 0 4px;
}
.step-item { display: flex; flex-direction: column; align-items: center; gap: 8px; }
.step-connector {
    flex: 1; height: 1px; background: rgba(255,255,255,0.08);
    margin: 0 4px; margin-bottom: 24px;
}
.step-dot {
    width: 28px; height: 28px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 11px; font-weight: 700;
    font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
}
.step-label {
    font-size: 10px; font-weight: 600; letter-spacing: 0.5px;
    text-transform: uppercase; white-space: nowrap;
    font-family: -apple-system, BlinkMacSystemFont, "Inter", sans-serif;
}
.step-upcoming .step-dot {
    background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.1);
    color: rgba(255,255,255,0.2);
}
.step-upcoming .step-label { color: rgba(255,255,255,0.2); }
.step-active .step-dot {
    background: #f43f5e; border: none; color: #fff;
    box-shadow: 0 0 0 4px rgba(244,63,94,0.18), 0 2px 8px rgba(244,63,94,0.4);
    transform: scale(1.08);
}
.step-active .step-label { color: #fb7185; }
.step-done .step-dot {
    background: rgba(244,63,94,0.15); border: 1px solid rgba(244,63,94,0.35); color: #fb7185;
}
.step-done .step-label { color: rgba(251,113,133,0.6); }
</style>"""


# ── Onboarding wizard ─────────────────────────────────────────────────────────
def _needs_onboarding() -> bool:
    if not CONFIG_PATH.exists():
        return True
    try:
        with open(CONFIG_PATH) as f:
            cfg = yaml.safe_load(f) or {}
        key = cfg.get("api_keys", {}).get("anthropic", "")
        return not key or key.startswith("YOUR_")
    except Exception:
        return True


def _ob_step_bar(current_step: int) -> None:
    """current_step is 1-based (1 = Welcome … 5 = Review)."""
    labels = ["Welcome", "API Keys", "Your Plan", "Portfolio", "Review"]
    items = []
    for i, label in enumerate(labels):
        n = i + 1
        if n < current_step:
            state, icon = "step-done", "✓"
        elif n == current_step:
            state, icon = "step-active", str(n)
        else:
            state, icon = "step-upcoming", str(n)
        items.append(
            f'<div class="step-item {state}">'
            f'<div class="step-dot">{icon}</div>'
            f'<span class="step-label">{label}</span>'
            f'</div>'
        )
        if i < len(labels) - 1:
            items.append('<div class="step-connector"></div>')
    st.markdown(
        '<div class="step-track">' + "".join(items) + "</div>",
        unsafe_allow_html=True,
    )


def _render_onboarding() -> None:
    st.markdown(_OB_CSS, unsafe_allow_html=True)
    step = st.session_state.get("ob_step", 0)
    st.markdown(
        '<div style="text-align:center;margin-bottom:6px;">'
        '<span style="font-size:28px;font-weight:700;letter-spacing:-0.5px;">Coin</span></div>'
        '<div style="text-align:center;font-size:13px;color:rgba(255,255,255,0.35);margin-bottom:40px;">'
        'Personal investment signal monitor</div>',
        unsafe_allow_html=True,
    )
    _ob_step_bar(step + 1)
    if   step == 0: _ob_welcome()
    elif step == 1: _ob_api_keys()
    elif step == 2: _ob_plan()
    elif step == 3: _ob_profile()
    elif step == 4: _ob_review()


def _ob_welcome() -> None:
    st.markdown(
        '<div class="ob-card">'
        '<div style="font-size:20px;font-weight:700;margin-bottom:8px;">Welcome to Coin</div>'
        '<div style="font-size:13px;color:rgba(255,255,255,0.55);line-height:1.7;margin-bottom:24px;">'
        'Coin watches live market data, macro signals, and news — and tells you exactly when to '
        'deploy capital, hold, or activate your recession reserve.'
        '</div>'
        '<div style="font-size:10px;font-weight:700;letter-spacing:0.8px;text-transform:uppercase;'
        'color:rgba(255,255,255,0.25);margin-bottom:16px;">What you\'ll set up</div>'
        '<div style="display:flex;flex-direction:column;gap:14px;">'

        '<div style="display:flex;align-items:flex-start;gap:14px;">'
        '<div style="width:28px;height:28px;border-radius:50%;background:rgba(244,63,94,0.12);'
        'border:1px solid rgba(244,63,94,0.3);display:flex;align-items:center;justify-content:center;'
        'font-size:11px;font-weight:700;color:#fb7185;flex-shrink:0;">1</div>'
        '<div><div style="font-size:13px;font-weight:600;margin-bottom:2px;">API Keys</div>'
        '<div style="font-size:12px;color:rgba(255,255,255,0.38);">'
        'Anthropic or OpenAI · FRED for macro data · NewsAPI for headlines</div></div>'
        '</div>'

        '<div style="display:flex;align-items:flex-start;gap:14px;">'
        '<div style="width:28px;height:28px;border-radius:50%;background:rgba(244,63,94,0.12);'
        'border:1px solid rgba(244,63,94,0.3);display:flex;align-items:center;justify-content:center;'
        'font-size:11px;font-weight:700;color:#fb7185;flex-shrink:0;">2</div>'
        '<div><div style="font-size:13px;font-weight:600;margin-bottom:2px;">Your Plan</div>'
        '<div style="font-size:12px;color:rgba(255,255,255,0.38);">'
        'Total capital, weekly deployment, recession reserve, and plan duration</div></div>'
        '</div>'

        '<div style="display:flex;align-items:flex-start;gap:14px;">'
        '<div style="width:28px;height:28px;border-radius:50%;background:rgba(244,63,94,0.12);'
        'border:1px solid rgba(244,63,94,0.3);display:flex;align-items:center;justify-content:center;'
        'font-size:11px;font-weight:700;color:#fb7185;flex-shrink:0;">3</div>'
        '<div><div style="font-size:13px;font-weight:600;margin-bottom:2px;">Your Portfolio</div>'
        '<div style="font-size:12px;color:rgba(255,255,255,0.38);">'
        'Existing holdings value, risk tolerance, and tickers to track</div></div>'
        '</div>'

        '</div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div style="margin-top:8px;"></div>', unsafe_allow_html=True)
    if st.button("Get started →", type="primary", use_container_width=True):
        st.session_state["ob_step"] = 1
        st.rerun()


def _ob_api_keys() -> None:
    st.markdown(
        '<div style="font-size:20px;font-weight:700;margin-bottom:4px;">API Keys</div>'
        '<div style="font-size:13px;color:rgba(255,255,255,0.4);margin-bottom:24px;">'
        'These connect Coin to live data. All have a free tier.</div>',
        unsafe_allow_html=True,
    )
    with st.form("ob_api_form"):
        # ── AI Provider selection ──────────────────────────────────────────────
        st.markdown(
            '<div style="font-size:13px;font-weight:600;margin-bottom:8px;">'
            'AI Provider <span class="tag-req">Required</span></div>',
            unsafe_allow_html=True,
        )
        ai_provider = st.radio(
            "AI Provider",
            ["anthropic", "openai"],
            index=0 if st.session_state.get("ob_ai_provider", "anthropic") == "anthropic" else 1,
            format_func=lambda p: "Anthropic (Claude Haiku + Sonnet)" if p == "anthropic" else "OpenAI (GPT-4o-mini + GPT-4o)",
            horizontal=True,
            label_visibility="collapsed",
        )

        if ai_provider == "anthropic":
            st.markdown(
                '<div style="font-size:13px;font-weight:600;margin:10px 0 6px 0;">'
                'Anthropic API Key</div>',
                unsafe_allow_html=True,
            )
            ai_key = st.text_input(
                "Anthropic key", type="password", placeholder="sk-ant-...",
                value=st.session_state.get("ob_anthropic_key", ""),
                label_visibility="collapsed",
            )
            st.markdown(
                '<p class="field-hint">Get your key at '
                '<a href="https://console.anthropic.com" target="_blank">console.anthropic.com</a></p>',
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                '<div style="font-size:13px;font-weight:600;margin:10px 0 6px 0;">'
                'OpenAI API Key</div>',
                unsafe_allow_html=True,
            )
            ai_key = st.text_input(
                "OpenAI key", type="password", placeholder="sk-...",
                value=st.session_state.get("ob_openai_key", ""),
                label_visibility="collapsed",
            )
            st.markdown(
                '<p class="field-hint">Get your key at '
                '<a href="https://platform.openai.com/api-keys" target="_blank">platform.openai.com</a></p>',
                unsafe_allow_html=True,
            )

        st.markdown('<div style="height:6px;"></div>', unsafe_allow_html=True)
        st.markdown(
            '<div style="font-size:13px;font-weight:600;margin-bottom:6px;">'
            'FRED <span class="tag-req">Required</span></div>',
            unsafe_allow_html=True,
        )
        fred = st.text_input(
            "FRED", placeholder="32-character hex key",
            value=st.session_state.get("ob_fred_key", ""),
            label_visibility="collapsed",
        )
        st.markdown(
            '<p class="field-hint">Free key at '
            '<a href="https://fred.stlouisfed.org/docs/api/api_key.html" target="_blank">'
            'fred.stlouisfed.org</a> — takes 30 seconds</p>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div style="font-size:13px;font-weight:600;margin-bottom:6px;">'
            'NewsAPI <span class="tag-opt">Optional</span></div>',
            unsafe_allow_html=True,
        )
        news = st.text_input(
            "NewsAPI", placeholder="Leave blank to skip",
            value=st.session_state.get("ob_news_key", ""),
            label_visibility="collapsed",
        )
        st.markdown(
            '<p class="field-hint">Free key at '
            '<a href="https://newsapi.org" target="_blank">newsapi.org</a></p>',
            unsafe_allow_html=True,
        )
        st.markdown('<div style="margin-top:4px;"></div>', unsafe_allow_html=True)
        c1, c2 = st.columns([1, 2])
        with c1:
            back = st.form_submit_button("← Back", use_container_width=True)
        with c2:
            nxt = st.form_submit_button("Next →", type="primary", use_container_width=True)

    if back:
        st.session_state["ob_step"] = 0
        st.rerun()
    if nxt:
        if not ai_key.strip():
            label = "Anthropic" if ai_provider == "anthropic" else "OpenAI"
            st.error(f"{label} API key is required.")
        elif not fred.strip():
            st.error("FRED API key is required.")
        else:
            st.session_state["ob_ai_provider"]   = ai_provider
            st.session_state["ob_anthropic_key"] = ai_key.strip() if ai_provider == "anthropic" else ""
            st.session_state["ob_openai_key"]    = ai_key.strip() if ai_provider == "openai"    else ""
            st.session_state["ob_fred_key"]      = fred.strip()
            st.session_state["ob_news_key"]      = news.strip()
            st.session_state["ob_step"] = 2
            st.rerun()


def _ob_plan() -> None:
    from datetime import date as _date, timedelta as _td
    st.markdown(
        '<div style="font-size:20px;font-weight:700;margin-bottom:4px;">Your Investment Plan</div>'
        '<div style="font-size:13px;color:rgba(255,255,255,0.4);margin-bottom:24px;">'
        'Define the capital you\'re deploying and your weekly rhythm.</div>',
        unsafe_allow_html=True,
    )
    with st.form("ob_plan_form"):
        total_capital = st.number_input(
            "Total capital to deploy ($)",
            value=st.session_state.get("ob_total_capital", 240000),
            min_value=1000, step=5000,
            help="Total you plan to invest over the full plan, including recession reserve.",
        )
        suggested_reserve = round((total_capital * 0.125) / 1000) * 1000
        override = st.checkbox(
            "Override suggested recession reserve",
            value=st.session_state.get("ob_override_reserve", False),
        )
        if override:
            recession_reserve = st.number_input(
                "Recession reserve ($)",
                value=st.session_state.get("ob_recession_reserve", suggested_reserve),
                min_value=0, step=1000,
                help="Held in SGOV/cash. Only deployed when recession signals fire.",
            )
        else:
            recession_reserve = suggested_reserve
            st.markdown(
                f'<div style="font-size:12px;color:rgba(255,255,255,0.35);margin:-4px 0 16px 0;">'
                f'Suggested recession reserve (12.5%): '
                f'<span style="color:#fb7185;font-weight:600;">${suggested_reserve:,.0f}</span></div>',
                unsafe_allow_html=True,
            )
        weekly_amount = st.number_input(
            "Weekly base deployment ($)",
            value=st.session_state.get("ob_weekly_amount", 10000),
            min_value=100, step=500,
            help="Normal week amount. Dip multipliers (1.5×–2.5×) scale this automatically.",
        )
        total_weeks = st.number_input(
            "Plan duration (weeks)",
            value=st.session_state.get("ob_total_weeks", 36),
            min_value=4, max_value=104, step=4,
        )
        end_date = _date.today() + _td(weeks=int(total_weeks))
        st.markdown(
            f'<div style="font-size:12px;color:rgba(255,255,255,0.35);margin:-4px 0 16px 0;">'
            f'Ends approximately <span style="color:rgba(255,255,255,0.6);">'
            f'{end_date.strftime("%-d %b %Y")}</span></div>',
            unsafe_allow_html=True,
        )
        st.markdown('<div style="margin-top:4px;"></div>', unsafe_allow_html=True)
        c1, c2 = st.columns([1, 2])
        with c1:
            back = st.form_submit_button("← Back", use_container_width=True)
        with c2:
            nxt = st.form_submit_button("Next →", type="primary", use_container_width=True)

    if back:
        st.session_state["ob_step"] = 1
        st.rerun()
    if nxt:
        st.session_state["ob_total_capital"]     = int(total_capital)
        st.session_state["ob_recession_reserve"] = int(recession_reserve)
        st.session_state["ob_override_reserve"]  = override
        st.session_state["ob_weekly_amount"]     = int(weekly_amount)
        st.session_state["ob_total_weeks"]       = int(total_weeks)
        st.session_state["ob_step"] = 3
        st.rerun()


def _ob_profile() -> None:
    _risk_opts = ["conservative", "moderate", "moderate-aggressive", "aggressive"]
    st.markdown(
        '<div style="font-size:20px;font-weight:700;margin-bottom:4px;">Your Portfolio</div>'
        '<div style="font-size:13px;color:rgba(255,255,255,0.4);margin-bottom:24px;">'
        'Used to calculate position sizes and flag concentration risks.</div>',
        unsafe_allow_html=True,
    )
    with st.form("ob_profile_form"):
        existing_value = st.number_input(
            "Existing portfolio total value ($)",
            value=st.session_state.get("ob_existing_value", 0),
            min_value=0, step=5000,
            help="Combined value of all current holdings — 401k, brokerage, etc.",
        )
        st.markdown(
            '<div style="font-size:13px;font-weight:600;margin:4px 0 8px 0;">Risk tolerance</div>',
            unsafe_allow_html=True,
        )
        risk = st.radio(
            "Risk tolerance", _risk_opts,
            index=_risk_opts.index(st.session_state.get("ob_risk", "moderate")),
            horizontal=True, label_visibility="collapsed",
        )
        st.markdown(
            '<div style="font-size:13px;font-weight:600;margin:16px 0 4px 0;">'
            'Tickers to track in your plan</div>'
            '<div style="font-size:12px;color:rgba(255,255,255,0.35);margin-bottom:8px;">'
            'One per line — weekly deployment will be spread across these positions.</div>',
            unsafe_allow_html=True,
        )
        tickers_raw = st.text_area(
            "Tickers", label_visibility="collapsed",
            value=st.session_state.get("ob_tickers_raw", "VOO\nQQQ\nVHT\nXLP\nXLE\nGLD\nBND"),
            height=140, placeholder="e.g.\nVOO\nQQQ\nGLD",
        )
        st.markdown('<div style="margin-top:4px;"></div>', unsafe_allow_html=True)
        c1, c2 = st.columns([1, 2])
        with c1:
            back = st.form_submit_button("← Back", use_container_width=True)
        with c2:
            nxt = st.form_submit_button("Review →", type="primary", use_container_width=True)

    # Ticker pills preview (from previous submission)
    prev = st.session_state.get("ob_tickers", [])
    if prev:
        pills = "".join(f'<span class="ticker-pill">{t}</span>' for t in prev)
        st.markdown(f'<div style="margin-top:10px;">{pills}</div>', unsafe_allow_html=True)

    if back:
        st.session_state["ob_step"] = 2
        st.rerun()
    if nxt:
        tickers = [t.strip().upper() for t in tickers_raw.splitlines() if t.strip()]
        if not tickers:
            st.error("Enter at least one ticker.")
        else:
            st.session_state["ob_existing_value"] = int(existing_value)
            st.session_state["ob_risk"]            = risk
            st.session_state["ob_tickers"]         = tickers
            st.session_state["ob_tickers_raw"]     = tickers_raw
            st.session_state["ob_step"] = 4
            st.rerun()


def _ob_review() -> None:
    total   = st.session_state.get("ob_total_capital", 240000)
    reserve = st.session_state.get("ob_recession_reserve", 30000)
    weekly  = st.session_state.get("ob_weekly_amount", 10000)
    weeks   = st.session_state.get("ob_total_weeks", 36)
    exist   = st.session_state.get("ob_existing_value", 0)
    risk    = st.session_state.get("ob_risk", "moderate")
    tickers = st.session_state.get("ob_tickers", [])
    has_news    = bool(st.session_state.get("ob_news_key", ""))
    ai_provider = st.session_state.get("ob_ai_provider", "anthropic")
    ai_label    = "Anthropic (Claude)" if ai_provider == "anthropic" else "OpenAI (GPT-4o)"
    pills = "".join(f'<span class="ticker-pill">{t}</span>' for t in tickers)

    st.markdown(
        '<div style="font-size:20px;font-weight:700;margin-bottom:24px;">Review & Launch</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="ob-card">'
        '<div class="review-section-label">API Keys</div>'
        '<table class="review-table">'
        f'<tr><td>AI Provider</td><td>{ai_label} ✓</td></tr>'
        '<tr><td>FRED</td><td>✓ Configured</td></tr>'
        f'<tr><td>NewsAPI</td><td>{"✓ Configured" if has_news else "— Skipped"}</td></tr>'
        '</table>'
        '<div class="review-section-label">Investment Plan</div>'
        '<table class="review-table">'
        f'<tr><td>Total Capital</td><td>${total:,}</td></tr>'
        f'<tr><td>Recession Reserve</td><td>${reserve:,}</td></tr>'
        f'<tr><td>Weekly Deployment</td><td>${weekly:,}</td></tr>'
        f'<tr><td>Duration</td><td>{weeks} weeks</td></tr>'
        '</table>'
        '<div class="review-section-label">Portfolio</div>'
        '<table class="review-table">'
        f'<tr><td>Existing Portfolio</td><td>${exist:,}</td></tr>'
        f'<tr><td>Risk Tolerance</td><td>{risk}</td></tr>'
        f'<tr><td>Tickers</td><td>{pills}</td></tr>'
        '</table>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div style="font-size:12px;color:rgba(255,255,255,0.3);text-align:center;'
        'margin:16px 0 12px 0;">Everything looks good. You can always update settings later.</div>',
        unsafe_allow_html=True,
    )
    c1, c2 = st.columns([1, 2])
    with c1:
        if st.button("← Back", use_container_width=True):
            st.session_state["ob_step"] = 3
            st.rerun()
    with c2:
        if st.button("Launch Coin →", type="primary", use_container_width=True):
            _ob_save()
            st.cache_data.clear()
            st.rerun()


def _ob_save() -> None:
    weekly      = st.session_state.get("ob_weekly_amount", 10000)
    weeks       = st.session_state.get("ob_total_weeks", 36)
    reserve     = st.session_state.get("ob_recession_reserve", 30000)
    ai_provider = st.session_state.get("ob_ai_provider", "anthropic")
    cfg = {
        "ai_provider": ai_provider,
        "api_keys": {
            "fred":      st.session_state.get("ob_fred_key", ""),
            "news_api":  st.session_state.get("ob_news_key", ""),
            "anthropic": st.session_state.get("ob_anthropic_key", ""),
            "openai":    st.session_state.get("ob_openai_key", ""),
        },
        "plan": {
            "weekly_base_amount": weekly,
            "total_weeks":        weeks,
            "total_capital":      st.session_state.get("ob_total_capital", 240000),
            "start_date":         None,
            "current_week":       1,
            "recession_reserve":  reserve,
            "phases": [
                {"name": "Phase 1 — Defensive Core",  "weeks": [1,  min(9,  weeks)], "base": weekly},
                {"name": "Phase 2 — Balanced Growth", "weeks": [10, min(18, weeks)], "base": weekly},
                {"name": "Phase 3 — Opportunistic",   "weeks": [19, min(27, weeks)], "base": weekly},
                {"name": "Phase 4 — Final Stretch",   "weeks": [28, weeks],          "base": max(weekly // 2, 1000)},
            ],
        },
        "dip_tiers": [
            {"label": "Normal week",   "min_drop": 0.0, "max_drop": 1.99,  "multiplier": 1.0},
            {"label": "Minor dip",     "min_drop": 2.0, "max_drop": 3.99,  "multiplier": 1.5},
            {"label": "Real pullback", "min_drop": 4.0, "max_drop": 5.99,  "multiplier": 2.0},
            {"label": "Flash crash",   "min_drop": 6.0, "max_drop": 999.0, "multiplier": 2.5},
        ],
        "tickers": {
            "plan_positions":    st.session_state.get("ob_tickers", ["VOO", "QQQ"]),
            "existing_holdings": [],
            "benchmark":         "^GSPC",
        },
        "recession_triggers": {
            "unemployment":    {"fred_series": "UNRATE", "threshold": 4.8},
            "yield_curve":     {"fred_series_2yr": "DGS2", "fred_series_10yr": "DGS10", "alert_on_uninversion": True},
            "market_drawdown": {"ticker": "^GSPC", "threshold_pct": -20.0},
        },
        "news": {
            "rss_feeds": [
                {"url": "https://feeds.reuters.com/reuters/businessNews",                     "name": "Reuters Business"},
                {"url": "https://feeds.a.dj.com/rss/RSSMarketsMain.xml",                     "name": "WSJ Markets"},
                {"url": "https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines",  "name": "MarketWatch"},
            ],
            "newsapi_keywords": ["Federal Reserve rate cut", "S&P 500 recession", "unemployment rate", "yield curve"],
            "max_articles_per_run": 20,
            "lookback_hours": 24,
        },
        "alerts": {
            "weekly_report_day":  "Monday",
            "weekly_report_time": "08:00",
            "daily_check_time":   "09:30",
            "menubar_colors": {
                "green": "All clear — deploy normally",
                "amber": "Watch signals elevated — review dashboard",
                "red":   "Action required — see report",
            },
        },
        "dashboard": {"port": 8501, "auto_refresh_seconds": 300},
    }
    profile = {
        "last_updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "existing_holdings": [
            {"account": "Portfolio", "estimated_value": st.session_state.get("ob_existing_value", 0)},
        ],
        "total_existing_portfolio": st.session_state.get("ob_existing_value", 0),
        "monthly_income_after_tax": None,
        "monthly_expenses":         None,
        "emergency_fund_months":    None,
        "risk_tolerance":           st.session_state.get("ob_risk", "moderate"),
        "investment_horizon_years": 10,
        "primary_goal":             "long-term wealth building",
        "recession_concern_level":  "medium",
        "total_capital_to_deploy":  st.session_state.get("ob_total_capital", 240000),
        "recession_reserve_amount": reserve,
        "max_single_stock_pct":     15,
        "max_sector_pct":           35,
        "max_tech_pct":             40,
    }
    with open(CONFIG_PATH, "w") as f:
        yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
    with open(PROFILE_PATH, "w") as f:
        yaml.dump(profile, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


# ── Init ──────────────────────────────────────────────────────────────────────
_init_db()
if _needs_onboarding():
    _render_onboarding()
    st.stop()
config = load_config()
api_keys = config.get("api_keys", {})

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown(
        '<div style="font-size:18px; font-weight:700; letter-spacing:-0.3px; margin-bottom:4px;">Coin</div>',
        unsafe_allow_html=True,
    )

    _rpt = get_latest_report()
    if _rpt:
        _alert = _rpt.get("alert_level", "GREEN")
        _dot_color = ALERT_COLORS.get(_alert, "#6b7280")
        _ts = _relative_time(_rpt.get("generated_at", ""))
        st.markdown(
            f'<div style="display:flex;align-items:center;gap:6px;font-size:12px;opacity:0.45;margin-bottom:4px;">'
            f'<div style="width:6px;height:6px;border-radius:50%;background:{_dot_color};flex-shrink:0;"></div>'
            f'Updated {_ts}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown('<div style="font-size:12px;opacity:0.35;margin-bottom:4px;">No report yet</div>', unsafe_allow_html=True)

    st.divider()

    page = st.radio("Navigation", NAV_PAGES, label_visibility="collapsed")

    st.divider()

    if st.button("↻  Run Check Now", type="primary", use_container_width=True):
        with st.spinner("Fetching market data..."):
            try:
                _run_check_now(config)
                st.success("Done.")
                st.rerun()
            except Exception as e:
                st.error(f"Failed: {e}")


# ── PAGE: This Week ───────────────────────────────────────────────────────────
if page == "This Week":
    from signals.portfolio import calculate_current_week
    from datetime import date as _date

    start_date_str = _get_start_date_str(config)
    total_weeks = config.get("plan", {}).get("total_weeks", 36)

    # First-run: no start date set
    if not start_date_str:
        st.title("This Week")
        st.markdown(
            '<div class="signal-banner" style="background:rgba(99,102,241,0.1);border:1px solid rgba(99,102,241,0.3);color:#a5b4fc;">'
            '<div class="signal-dot" style="background:#6366f1;"></div>'
            'Set your plan start date to begin tracking week numbers automatically.</div>',
            unsafe_allow_html=True,
        )
        with st.form("start_date_form"):
            chosen = st.date_input(
                "When does Week 1 begin?",
                value=_date.today(),
                help="The Monday your DCA plan kicks off. You can change this later in Settings.",
            )
            if st.form_submit_button("Set Start Date", type="primary"):
                _save_start_date(chosen)
                st.rerun()
        st.stop()

    report = get_latest_report()

    if not report:
        st.title("This Week")
        st.info("No report yet. Click **↻ Run Check Now** in the sidebar.")
        st.stop()

    gen_at = report.get("generated_at", "")
    try:
        gen_dt = datetime.fromisoformat(gen_at)
        if gen_dt.tzinfo is None:
            gen_dt = gen_dt.replace(tzinfo=timezone.utc)
        age_days = (datetime.now(timezone.utc) - gen_dt).days
        if age_days >= 8:
            st.warning(f"Report is {age_days} days old — run a fresh check.")
    except Exception:
        pass

    alert_level  = report.get("alert_level", "GREEN")
    deploy       = report.get("market", {}).get("deploy_amount", 0)
    dip_tier     = report.get("market", {}).get("dip_tier", "Normal week")
    multiplier   = report.get("market", {}).get("multiplier", 1.0)
    phase        = report.get("phase", "")
    current_week = calculate_current_week(config)

    border_color = _alert_color(alert_level)
    tier_color   = TIER_COLORS.get(dip_tier, "#6b7280")

    st.title("This Week")
    _last_updated_bar(report.get("_db_created_at", ""))

    # ── KPI bar ───────────────────────────────────────────────────────────────
    deploy_logs      = get_deployment_history(total_weeks)
    actually_deployed = sum(d.get("deployed_amount", 0) or 0 for d in deploy_logs if d.get("deployed"))
    weeks_deployed   = sum(1 for d in deploy_logs if d.get("deployed"))
    weeks_skipped    = sum(1 for d in deploy_logs if not d.get("deployed") and d.get("week_number"))
    _plan_cfg = config.get("plan", {})
    total_plan_capital = _plan_cfg.get("total_capital") or (_plan_cfg.get("weekly_base_amount", 10000) * total_weeks)
    remaining_capital  = max(0, total_plan_capital - actually_deployed)

    st.markdown(
        f'<div class="kpi-grid">'
        f'{_kpi("Plan Week", f"{current_week} / {total_weeks}", f"Started {start_date_str}")}'
        f'{_kpi("Actually Deployed", f"${actually_deployed:,.0f}", f"{weeks_deployed} weeks")}'
        f'{_kpi("Remaining", f"${remaining_capital:,.0f}", f"{total_weeks - current_week} weeks left")}'
        f'{_kpi("Plan Total", f"${total_plan_capital:,.0f}", f"{weeks_skipped} skipped")}'
        f'</div>',
        unsafe_allow_html=True,
    )

    # ── Deploy card ───────────────────────────────────────────────────────────
    st.markdown(f"""
<span class="tier-badge" style="background:{tier_color}20;color:{tier_color};border:1px solid {tier_color}50;">{dip_tier}</span>
<div class="deploy-card" style="background:linear-gradient(135deg,{border_color}10 0%,{border_color}04 100%);border:1px solid {border_color}35;">
  <div class="deploy-amount">${deploy:,.0f}</div>
  <div class="deploy-sub">{multiplier}× multiplier &nbsp;·&nbsp; {phase} &nbsp;·&nbsp; Week {current_week} of {total_weeks}</div>
  <div class="deploy-ts">Generated {_relative_time(gen_at)}</div>
</div>
""", unsafe_allow_html=True)

    # ── Trades ────────────────────────────────────────────────────────────────
    st.markdown('<div class="section-label">Trades</div>', unsafe_allow_html=True)
    positions = report.get("positions", {})
    if positions:
        df_trades = pd.DataFrame([{
            "Ticker":    ticker,
            "Amount ($)": pos.get("dollar_amount", 0),
            "~Shares":   pos.get("approx_shares", 0),
            "Price":     pos.get("price", 0),
            "Alloc %":   pos.get("pct", 0) * 100,
        } for ticker, pos in positions.items()])
        st.dataframe(
            df_trades,
            use_container_width=True,
            hide_index=True,
            column_config={
                "Amount ($)": st.column_config.NumberColumn(format="$%.0f"),
                "~Shares":   st.column_config.NumberColumn(format="%.3f"),
                "Price":     st.column_config.NumberColumn(format="$%.2f"),
                "Alloc %":   st.column_config.NumberColumn(format="%.0f%%"),
            },
        )
    else:
        st.caption("No position breakdown available.")

    # ── Reserve ───────────────────────────────────────────────────────────────
    reserve      = report.get("reserve", {})
    action_val   = reserve.get("action", "HOLD")
    reserve_label = RESERVE_LABELS.get(action_val, action_val)
    reserve_color = {"HOLD": "#22c55e", "DEPLOY_HALF": "#f59e0b", "DEPLOY_FULL": "#ef4444"}.get(action_val, "#6b7280")
    reserve_dot   = {"HOLD": "#22c55e", "DEPLOY_HALF": "#f59e0b", "DEPLOY_FULL": "#ef4444"}.get(action_val, "#6b7280")
    st.markdown(f"""
<div class="reserve-row" style="background:{reserve_color}0e;border:1px solid {reserve_color}35;">
  <div style="width:10px;height:10px;border-radius:50%;background:{reserve_dot};margin-top:3px;flex-shrink:0;"></div>
  <div>
    <div class="reserve-label">Recession Reserve — {reserve_label}</div>
    <div class="reserve-sub">{reserve.get("message", "")}</div>
  </div>
</div>
""", unsafe_allow_html=True)

    # ── Deployment log ────────────────────────────────────────────────────────
    st.divider()
    existing_log = get_deployment_for_week(current_week)

    if existing_log and existing_log.get("deployed") is not None:
        logged_amount = existing_log.get("deployed_amount", 0) or 0
        was_deployed  = bool(existing_log.get("deployed", 0))
        status_color  = "#22c55e" if was_deployed else "#6b7280"
        status_icon   = "✓" if was_deployed else "↷"
        status_text   = f"${logged_amount:,.0f} deployed" if was_deployed else "Skipped"
        note_html = f'<div class="log-status-sub">{existing_log["notes"]}</div>' if existing_log.get("notes") else ""
        st.markdown(f"""
<div class="log-status" style="border-color:{status_color}30;">
  <div style="width:28px;height:28px;border-radius:8px;background:{status_color}20;display:flex;align-items:center;justify-content:center;flex-shrink:0;font-size:13px;font-weight:700;color:{status_color};">{status_icon}</div>
  <div>
    <div class="log-status-text">Week {current_week} — {status_text}</div>
    {note_html}
  </div>
</div>
""", unsafe_allow_html=True)
        log_open = st.toggle("Edit log", value=False, key="edit_log_toggle")
    else:
        st.markdown(f'<div class="section-label">Log Week {current_week}</div>', unsafe_allow_html=True)
        log_open = True

    if log_open:
        qcol1, qcol2 = st.columns([3, 1])
        with qcol2:
            if st.button("⏭  Skip week", use_container_width=True):
                db.save_deployment_log(
                    week_number=current_week, report_date=gen_at[:10],
                    recommended_amount=deploy, deployed_amount=0.0,
                    deployed=False, notes="Skipped",
                )
                st.cache_data.clear()
                st.rerun()

        with qcol1:
            with st.form("deployment_log_form", clear_on_submit=False):
                col_d1, col_d2 = st.columns([1, 2])
                with col_d1:
                    did_deploy = st.radio("Status", ["Full", "Partial"], index=0, horizontal=True)
                with col_d2:
                    default_amount = float(existing_log.get("deployed_amount") or deploy) if existing_log else float(deploy)
                    actual_amount  = st.number_input("Amount deployed ($)", value=default_amount, step=100.0, min_value=0.0)
                notes = st.text_input(
                    "Notes (optional)",
                    value=existing_log.get("notes", "") if existing_log else "",
                    placeholder="e.g. 'Bought VTI only' / 'Deploying Tuesday'",
                )
                if st.form_submit_button("✓  Save deployment", type="primary"):
                    db.save_deployment_log(
                        week_number=current_week, report_date=gen_at[:10],
                        recommended_amount=deploy, deployed_amount=actual_amount,
                        deployed=True, notes=notes,
                    )
                    st.cache_data.clear()
                    st.rerun()

    # ── Sell Signals ──────────────────────────────────────────────────────────
    st.divider()
    macro_triggers = report.get("macro", {}).get("triggers_firing", 0)
    _cfg_hash = str(sorted(config.items()))
    sell_signals = get_sell_signals(_cfg_hash, macro_triggers)

    _SIGNAL_COLORS = {
        "SELL":   ("#ef4444", "#ef444420", "#ef444440"),
        "REDUCE": ("#f97316", "#f9731620", "#f9731640"),
        "TRIM":   ("#f59e0b", "#f59e0b20", "#f59e0b40"),
    }
    _URGENCY_BADGE = {
        "HIGH":   ("background:#ef4444;color:#fff",),
        "MEDIUM": ("background:#f59e0b;color:#000",),
        "LOW":    ("background:rgba(255,255,255,0.12);color:rgba(255,255,255,0.7)",),
    }

    st.markdown('<div class="section-label">Sell Signals</div>', unsafe_allow_html=True)
    if sell_signals:
        for sig in sell_signals:
            s_type = sig.get("signal", "TRIM")
            urgency = sig.get("urgency", "LOW")
            color, bg, border = _SIGNAL_COLORS.get(s_type, ("#6b7280", "#6b728020", "#6b728040"))
            badge_style = _URGENCY_BADGE.get(urgency, _URGENCY_BADGE["LOW"])[0]
            wc = sig.get("weekly_change", 0)
            dd = sig.get("drawdown", 0)
            wc_str = f"{wc:+.1f}% wk" if wc else ""
            dd_str = f"{dd:.1f}% from high" if dd else ""
            meta = " · ".join(x for x in [wc_str, dd_str] if x)
            st.markdown(f"""
<div class="signal-card" style="background:{bg};border-color:{border};">
  <div class="signal-card-header">
    <span class="signal-badge" style="background:{color}25;color:{color};border:1px solid {color}50;">{s_type}</span>
    <span class="signal-card-ticker">{sig['ticker']}</span>
    <span class="signal-badge" style="{badge_style};margin-left:auto;">{urgency}</span>
  </div>
  <div class="signal-card-reason">{sig.get('reason','')}</div>
  <div class="signal-card-action">{sig.get('action','')}</div>
  {f'<div class="signal-meta">{meta}</div>' if meta else ''}
</div>""", unsafe_allow_html=True)
    else:
        st.markdown(
            '<div style="font-size:13px;color:rgba(255,255,255,0.35);padding:12px 0;">No sell signals — all positions look fine.</div>',
            unsafe_allow_html=True,
        )

    # ── Watch Tomorrow ────────────────────────────────────────────────────────
    st.divider()
    watch_conditions = get_watch_conditions(_cfg_hash)

    _WATCH_COLORS = {
        "HIGH":   ("#ef4444", "#ef444415", "#ef444435"),
        "MEDIUM": ("#f59e0b", "#f59e0b15", "#f59e0b35"),
        "LOW":    ("#6b7280", "#6b728015", "#6b728035"),
    }

    st.markdown('<div class="section-label">Watch Tomorrow</div>', unsafe_allow_html=True)
    if watch_conditions:
        for cond in watch_conditions:
            urgency = cond.get("urgency", "LOW")
            color, bg, border = _WATCH_COLORS.get(urgency, _WATCH_COLORS["LOW"])
            detail_html = (
                f'<div class="watch-detail">{cond["detail"]}</div>'
                if cond.get("detail") else ""
            )
            st.markdown(f"""
<div class="watch-item" style="background:{bg};border-color:{border};">
  <div style="display:flex;align-items:center;gap:8px;margin-bottom:4px;">
    <div style="width:7px;height:7px;border-radius:50%;background:{color};flex-shrink:0;"></div>
    <div class="watch-subject">{cond['subject']}</div>
    <span class="signal-badge" style="background:{color}25;color:{color};border:1px solid {color}45;margin-left:auto;">{urgency}</span>
  </div>
  <div class="watch-condition">{cond.get('condition','')}</div>
  {detail_html}
</div>""", unsafe_allow_html=True)
    else:
        st.markdown(
            '<div style="font-size:13px;color:rgba(255,255,255,0.35);padding:12px 0;">Nothing notable to watch — markets look calm.</div>',
            unsafe_allow_html=True,
        )

    # ── Why this week ─────────────────────────────────────────────────────────
    with st.expander("Why this week?"):
        action_text  = report.get("action", "")
        reasoning    = report.get("reasoning", "")
        news_summary = report.get("news_summary", "")
        if action_text:
            st.markdown(f"**{action_text}**")
        if reasoning:
            st.markdown(reasoning)
        if news_summary:
            st.divider()
            st.markdown("**Market context**")
            st.markdown(news_summary)


# ── PAGE: Market Signals ──────────────────────────────────────────────────────
elif page == "Market Signals":
    st.title("Market Signals")

    snapshot = get_macro_snapshot()
    if not snapshot:
        st.warning("No macro data yet. Click **↻ Run Check Now** in the sidebar.")
        st.stop()

    _last_updated_bar(snapshot.get("captured_at", ""))

    unemp_val   = snapshot.get("unemployment_rate", 0) or 0
    unemp_thresh = config.get("recession_triggers", {}).get("unemployment", {}).get("threshold", 4.8)
    unemp_firing = unemp_val > unemp_thresh

    yc_val    = snapshot.get("yield_curve_spread", 0) or 0
    yc_inverted = yc_val < 0

    dd_val    = snapshot.get("sp500_drawdown_pct", 0) or 0
    dd_thresh = config.get("recession_triggers", {}).get("market_drawdown", {}).get("threshold_pct", -20.0)
    dd_firing = dd_val <= dd_thresh

    hard_triggers = sum([unemp_firing, dd_firing])

    if hard_triggers == 0 and not yc_inverted:
        summary_msg   = "All recession indicators are normal. No action required."
        summary_color = "#22c55e"
    elif hard_triggers == 0 and yc_inverted:
        summary_msg   = "Yield curve is inverted — watch for uninversion signal. All other indicators normal."
        summary_color = "#f59e0b"
    elif hard_triggers == 1:
        summary_msg   = "1 recession trigger is active. Monitor closely."
        summary_color = "#f97316"
    else:
        summary_msg   = f"{hard_triggers} recession triggers active. Consider activating your reserve."
        summary_color = "#ef4444"

    st.markdown(f"""
<div class="signal-banner" style="background:{summary_color}12;border:1px solid {summary_color}40;color:{summary_color};">
  <div class="signal-dot" style="background:{summary_color};box-shadow:0 0 8px {summary_color}60;"></div>
  {summary_msg}
</div>
""", unsafe_allow_html=True)

    col1, col2, col3 = st.columns(3)

    with col1:
        color  = "#ef4444" if unemp_firing else "#22c55e"
        status = "Trigger active" if unemp_firing else f"{unemp_thresh - unemp_val:.1f}% below threshold"
        st.markdown(f"""
<div class="trigger-card" style="background:{color}0c;border:1px solid {color}35;">
  <div class="trigger-title">Unemployment Rate</div>
  <div class="trigger-value" style="color:{color};">{unemp_val:.1f}%</div>
  <div class="trigger-status">{"🔴 " if unemp_firing else "✓ "}{status}</div>
  <div class="trigger-note">Threshold: {unemp_thresh}%</div>
</div>
""", unsafe_allow_html=True)

    with col2:
        color  = "#f59e0b" if yc_inverted else "#22c55e"
        status = "Inverted — watch for uninversion" if yc_inverted else "Normal — curve is positive"
        st.markdown(f"""
<div class="trigger-card" style="background:{color}0c;border:1px solid {color}35;">
  <div class="trigger-title">Yield Curve (10yr − 2yr)</div>
  <div class="trigger-value" style="color:{color};">{yc_val:+.2f}%</div>
  <div class="trigger-status">{"⚠ " if yc_inverted else "✓ "}{status}</div>
  <div class="trigger-note">Trigger: uninversion after 60+ inverted days</div>
</div>
""", unsafe_allow_html=True)

    with col3:
        gap    = abs(dd_val - dd_thresh)
        color  = "#ef4444" if dd_firing else "#22c55e"
        status = "Trigger active — deep drawdown" if dd_firing else f"{gap:.1f}% above trigger level"
        st.markdown(f"""
<div class="trigger-card" style="background:{color}0c;border:1px solid {color}35;">
  <div class="trigger-title">S&P 500 Drawdown from High</div>
  <div class="trigger-value" style="color:{color};">{dd_val:.1f}%</div>
  <div class="trigger-status">{"🔴 " if dd_firing else "✓ "}{status}</div>
  <div class="trigger-note">Threshold: {dd_thresh}%</div>
</div>
""", unsafe_allow_html=True)

    st.divider()

    st.markdown("#### Yield Curve Spread")
    st.markdown(
        '<div style="font-size:13px;color:rgba(255,255,255,0.55);line-height:1.6;margin-bottom:1.25rem;">'
        'The spread between the 10-year and 2-year US Treasury yields. '
        'When it turns negative (inverted), short-term borrowing costs exceed long-term ones — '
        'a signal that markets expect economic slowdown. '
        'Inversion alone is not the trigger here; the recession signal fires on '
        '<strong style="color:rgba(255,255,255,0.8);">uninversion after 60+ consecutive inverted days</strong>, '
        'because that is historically when recession risk peaks and equity sell-offs tend to follow. '
        'Watch for the spread crossing back above zero after a prolonged dip — that is the moment to act.'
        '</div>',
        unsafe_allow_html=True,
    )

    fred_key = api_keys.get("fred", "")
    if fred_key and fred_key != "YOUR_FRED_API_KEY":
        yc_df = get_yc_history(fred_key)
        if not yc_df.empty:
            curve_state = "Currently Inverted" if yc_inverted else "Currently Normal"
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=yc_df["date"], y=yc_df["spread"], name="Spread",
                line=dict(color="#6366f1", width=2),
                fill="tozeroy", fillcolor="rgba(99,102,241,0.07)",
            ))
            fig.add_hline(y=0, line_dash="dot", line_color="rgba(239,68,68,0.6)",
                          annotation_text="Inversion line",
                          annotation_font=dict(color="rgba(239,68,68,0.7)", size=11))
            _chart(fig, f"Yield Curve Spread — {curve_state}")
            fig.update_layout(showlegend=False)
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Add your FRED API key in Settings to see yield curve history.")

    reports_hist = get_report_history(12)
    if reports_hist:
        df_hist = pd.DataFrame([{
            "Date":   r.get("report_date", "")[:10] or f"Wk {r.get('week_number', i+1)}",
            "Amount": r.get("deploy_amount", 0) or 0,
            "Tier":   r.get("dip_tier") or "Normal week",
        } for i, r in enumerate(reversed(reports_hist))])
        fig2 = px.bar(df_hist, x="Date", y="Amount", color="Tier",
                      color_discrete_map=TIER_COLORS)
        _chart(fig2, "Last 12 Weeks — Deployment by Market Condition")
        st.plotly_chart(fig2, use_container_width=True)


# ── PAGE: Plan Overview ────────────────────────────────────────────────────────
elif page == "Plan Overview":
    st.title("Plan Overview")
    _last_updated_bar(_rpt.get("_db_created_at", "") if _rpt else "")

    from signals.portfolio import get_plan_progress, calculate_current_week

    @st.cache_data(ttl=60)
    def _get_progress() -> dict:
        return get_plan_progress(config)

    progress         = _get_progress()
    total_weeks      = config.get("plan", {}).get("total_weeks", 36)
    current_week     = calculate_current_week(config)
    start_date_str   = _get_start_date_str(config)
    deployed_pct     = progress["pct_complete"]

    _p_deployed   = f"${progress['actually_deployed']:,.0f}"
    _p_remaining  = f"${progress['capital_remaining']:,.0f}"
    _p_total      = f"${progress['total_plan_capital']:,.0f}"
    _p_wk_dep     = f"{progress['weeks_deployed']} weeks"
    _p_wk_rem     = f"{progress['weeks_remaining']} weeks left"
    _p_wk_skip    = f"{progress['weeks_skipped']} skipped"
    _p_started    = f"Started {start_date_str}" if start_date_str else ""
    st.markdown(
        f'<div class="kpi-grid">'
        f'{_kpi("Plan Week", f"{current_week} / {total_weeks}", _p_started)}'
        f'{_kpi("Actually Deployed", _p_deployed, _p_wk_dep, accent=True)}'
        f'{_kpi("Remaining Capital", _p_remaining, _p_wk_rem)}'
        f'{_kpi("Plan Total", _p_total, _p_wk_skip)}'
        f'</div>',
        unsafe_allow_html=True,
    )
    st.progress(min(deployed_pct / 100, 1.0))
    st.caption(f"{deployed_pct:.1f}% of plan capital deployed")

    st.divider()

    reports     = get_report_history(36)
    deploy_logs = {d["week_number"]: d for d in get_deployment_history(36)}

    if not reports:
        st.info("No reports yet. Click **↻ Run Check Now** in the sidebar.")
    else:
        rows = []
        for r in reports:
            wk  = r.get("week_number")
            log = deploy_logs.get(wk, {})
            deployed = log.get("deployed", None)
            actual   = log.get("deployed_amount", None)
            if deployed is None:
                status = "—"
            elif deployed:
                status = f"✓  ${actual:,.0f}" if actual else "✓"
            else:
                status = "↷  Skipped"
            rows.append({
                "Week":           wk,
                "Date":           r.get("report_date", "")[:10],
                "S&P 500":        r.get("sp500_weekly_change", 0) or 0,
                "Tier":           r.get("dip_tier") or "Normal week",
                "Recommended ($)": r.get("deploy_amount", 0) or 0,
                "Risk":           r.get("risk_level") or "UNKNOWN",
                "Deployed":       status,
            })

        st.dataframe(
            pd.DataFrame(rows),
            use_container_width=True,
            hide_index=True,
            column_config={
                "S&P 500":        st.column_config.NumberColumn(format="%.2f%%"),
                "Recommended ($)": st.column_config.NumberColumn(format="$%.0f"),
            },
        )

        chart_rows = []
        for r in reversed(reports):
            wk  = r.get("week_number")
            log = deploy_logs.get(wk, {})
            chart_rows.append({
                "Date":      r.get("report_date", "")[:10] or f"Wk {wk}",
                "Recommended": r.get("deploy_amount", 0) or 0,
                "Deployed":  log.get("deployed_amount", 0) or 0 if log.get("deployed") else None,
            })

        df_chart = pd.DataFrame(chart_rows)
        fig = go.Figure()
        fig.add_trace(go.Bar(x=df_chart["Date"], y=df_chart["Recommended"],
                             name="Recommended", marker_color="rgba(99,102,241,0.4)"))
        fig.add_trace(go.Bar(x=df_chart["Date"], y=df_chart["Deployed"],
                             name="Deployed", marker_color="#22c55e"))
        fig.update_layout(barmode="overlay")
        _chart(fig, "Recommended vs. Actually Deployed")
        st.plotly_chart(fig, use_container_width=True)

    plan_tickers    = config.get("tickers", {}).get("plan_positions", [])
    holding_tickers = config.get("tickers", {}).get("existing_holdings", [])
    all_tickers     = list(dict.fromkeys(plan_tickers + holding_tickers))

    with st.expander("View price charts"):
        chart_tickers = st.multiselect("Tickers", all_tickers, default=plan_tickers[:4])
        if chart_tickers:
            norm_data = {}
            raw_hists = {}
            for ticker in chart_tickers:
                hist = get_price_history(ticker)
                if not hist.empty:
                    close = hist["Close"]
                    if hasattr(close, "squeeze"):
                        close = close.squeeze()
                    vals = close.values
                    raw_hists[ticker] = (hist.index, vals)
                    if len(vals) > 0 and vals[0] > 0:
                        norm_data[ticker] = vals / vals[0] * 100

            if norm_data:
                palette = ["#6366f1", "#22c55e", "#f59e0b", "#ef4444", "#8b5cf6", "#06b6d4"]
                fig_norm = go.Figure()
                for i, (ticker, vals) in enumerate(norm_data.items()):
                    idx = raw_hists[ticker][0]
                    fig_norm.add_trace(go.Scatter(
                        x=idx, y=vals, name=ticker, mode="lines",
                        line=dict(color=palette[i % len(palette)], width=2),
                    ))
                fig_norm.add_hline(y=100, line_dash="dot", line_color="rgba(255,255,255,0.15)")
                _chart(fig_norm, "Relative Performance (indexed to 100)")
                fig_norm.update_layout(yaxis_title="% of Start Price")
                st.plotly_chart(fig_norm, use_container_width=True)


# ── PAGE: News ────────────────────────────────────────────────────────────────
elif page == "News":
    st.title("News")

    report = get_latest_report()
    if not report:
        st.info("No report yet. Click **↻ Run Check Now** in the sidebar.")
        st.stop()

    _last_updated_bar(report.get("_db_created_at", ""))

    summary = report.get("news_summary", "")
    if summary:
        st.markdown(
            f'<div style="background:rgba(99,102,241,0.06);border:1px solid rgba(99,102,241,0.18);'
            f'border-radius:14px;padding:20px 24px;font-size:14px;line-height:1.7;margin-bottom:24px;">'
            f'{summary}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.caption("No AI summary available — run a fresh check.")

    headlines = report.get("headlines", [])
    if headlines:
        st.markdown('<div class="section-label">Headlines</div>', unsafe_allow_html=True)
        for art in headlines:
            pub = art.get("published_at", "")
            age = _relative_time(pub) if pub else ""
            label = f"{art.get('title', '(no title)')}  ·  {age}"
            with st.expander(label):
                st.caption(f"{art.get('source', '')} · {pub[:10] if pub else '—'}")
                body = art.get("summary", "")
                if body:
                    st.write(body)
                if art.get("url"):
                    st.markdown(f"[Read full article →]({art['url']})")


# ── PAGE: Settings ─────────────────────────────────────────────────────────────
elif page == "Settings":
    from datetime import date as _date
    st.title("Settings")

    # ── Plan timeline ─────────────────────────────────────────────────────────
    st.markdown("### Plan Timeline")
    start_date_str  = _get_start_date_str(config)
    total_weeks_cfg = config.get("plan", {}).get("total_weeks", 36)

    with st.form("start_date_settings_form"):
        current_val = _date.fromisoformat(start_date_str) if start_date_str else _date.today()
        total_capital_cfg = int(config.get("plan", {}).get("total_capital") or
                                config.get("plan", {}).get("weekly_base_amount", 10000) * total_weeks_cfg)
        c1, c2, c3 = st.columns(3)
        with c1:
            new_start = st.date_input("Week 1 start date", value=current_val,
                                      help="The Monday your plan began. Week numbers auto-calculate from this.")
        with c2:
            new_total_weeks = st.number_input("Total plan weeks", value=total_weeks_cfg,
                                              min_value=1, max_value=104, step=1)
        with c3:
            new_total_capital = st.number_input("Total plan capital ($)", value=total_capital_cfg,
                                                min_value=0, step=10000,
                                                help="Total capital to deploy over the full plan, including recession reserve.")
        if st.form_submit_button("Save Timeline", type="primary"):
            _save_start_date(new_start)
            with open(CONFIG_PATH) as f:
                cfg = yaml.safe_load(f)
            cfg.setdefault("plan", {})["total_weeks"] = int(new_total_weeks)
            cfg["plan"]["total_capital"] = int(new_total_capital)
            with open(CONFIG_PATH, "w") as f:
                yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True)
            st.cache_data.clear()
            st.success(f"Plan starts {new_start.isoformat()} · {int(new_total_weeks)} weeks · ${new_total_capital:,.0f} total.")
            st.rerun()

    if start_date_str:
        from signals.portfolio import calculate_current_week
        wk = calculate_current_week(config)
        st.caption(f"Currently on Week {wk} of {total_weeks_cfg}")

    st.divider()

    # ── AI Provider ───────────────────────────────────────────────────────────
    st.markdown("### AI Provider")
    st.caption("Choose which AI model powers news summaries, signal scoring, and plan analysis.")

    cur_provider = config.get("ai_provider", "anthropic")
    cur_ant_key  = api_keys.get("anthropic", "")
    cur_oai_key  = api_keys.get("openai", "")

    with st.form("ai_provider_form"):
        new_provider = st.radio(
            "Provider",
            ["anthropic", "openai"],
            index=0 if cur_provider == "anthropic" else 1,
            format_func=lambda p: "Anthropic (Claude)" if p == "anthropic" else "OpenAI (GPT-4o)",
            horizontal=True,
        )

        col_a, col_b = st.columns(2)
        with col_a:
            new_ant_key = st.text_input(
                "Anthropic API key",
                value=cur_ant_key,
                type="password",
                placeholder="sk-ant-...",
                help="console.anthropic.com — uses claude-haiku for summaries, claude-sonnet for scoring",
            )
        with col_b:
            new_oai_key = st.text_input(
                "OpenAI API key",
                value=cur_oai_key,
                type="password",
                placeholder="sk-...",
                help="platform.openai.com — uses gpt-4o-mini for summaries, gpt-4o for scoring",
            )

        active_model = (
            "claude-haiku-4-5 (summary) · claude-sonnet-4-6 (scoring)"
            if new_provider == "anthropic"
            else "gpt-4o-mini (summary) · gpt-4o (scoring)"
        )
        st.caption(f"Active models: {active_model}")

        if st.form_submit_button("Save AI Settings", type="primary"):
            with open(CONFIG_PATH) as _f:
                _cfg = yaml.safe_load(_f)
            _cfg["ai_provider"] = new_provider
            _cfg.setdefault("api_keys", {})["anthropic"] = new_ant_key
            _cfg["api_keys"]["openai"] = new_oai_key
            with open(CONFIG_PATH, "w") as _f:
                yaml.dump(_cfg, _f, default_flow_style=False, allow_unicode=True)
            st.cache_data.clear()
            provider_label = "Anthropic (Claude)" if new_provider == "anthropic" else "OpenAI (GPT-4o)"
            st.success(f"AI provider set to {provider_label}.")
            st.rerun()

    st.divider()

    # ── Financial profile ─────────────────────────────────────────────────────
    st.markdown("### Financial Profile")
    st.caption("Tell me what's changed and I'll recalibrate the plan.")

    profile  = load_profile()
    existing = profile.get("existing_holdings", [])

    cur_401k      = int(next((h.get("estimated_value", 0) or 0 for h in existing if h.get("account") == "401k"), 0))
    cur_msft      = int(next((h.get("estimated_value", 0) or 0 for h in existing if h.get("ticker") == "MSFT"), 0))
    rob_entry     = next((h for h in existing if h.get("account") == "Robinhood"), {})
    cur_robinhood = int(rob_entry.get("total_estimated_value", 0) or 0)
    cur_weekly    = int(config.get("plan", {}).get("weekly_base_amount", 10000))
    cur_reserve   = int(profile.get("recession_reserve_amount", 30000) or 30000)
    cur_risk      = profile.get("risk_tolerance", "moderate-aggressive")

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**Portfolio Values**")
        new_401k      = st.number_input("401(k) value ($)",        value=cur_401k,      step=1000)
        new_msft      = st.number_input("MSFT Brokerage value ($)", value=cur_msft,      step=1000)
        new_robinhood = st.number_input("Robinhood total value ($)", value=cur_robinhood, step=1000)
    with col2:
        st.markdown("**Plan Parameters**")
        new_weekly_deploy    = st.number_input("Weekly deploy amount ($)", value=cur_weekly,  step=500)
        new_recession_reserve = st.number_input("Recession reserve ($)",   value=cur_reserve, step=1000)
        risk_options = ["conservative", "moderate", "moderate-aggressive", "aggressive"]
        new_risk = st.selectbox("Risk tolerance", risk_options,
                                index=risk_options.index(cur_risk) if cur_risk in risk_options else 2)

    free_text = st.text_area("Anything else?", placeholder="e.g. 'Got a raise of $20K/year'", height=70)

    changed_fields = []
    if new_401k      != cur_401k:      changed_fields.append(("401(k)",          cur_401k,      new_401k,      "dollar"))
    if new_msft      != cur_msft:      changed_fields.append(("MSFT Brokerage",  cur_msft,      new_msft,      "dollar"))
    if new_robinhood != cur_robinhood: changed_fields.append(("Robinhood",        cur_robinhood, new_robinhood, "dollar"))
    if new_weekly_deploy    != cur_weekly:  changed_fields.append(("Weekly deploy",     cur_weekly,  new_weekly_deploy,    "dollar"))
    if new_recession_reserve != cur_reserve: changed_fields.append(("Recession reserve", cur_reserve, new_recession_reserve, "dollar"))
    if new_risk      != cur_risk:      changed_fields.append(("Risk tolerance",   cur_risk,      new_risk,      "text"))
    if free_text.strip():              changed_fields.append(("Note",             "",            free_text.strip(), "text"))

    if changed_fields:
        st.markdown("---")
        st.markdown("**Review changes before submitting:**")
        for name, old, new, kind in changed_fields:
            if kind == "dollar":
                delta = new - old
                sign  = "+" if delta >= 0 else ""
                st.markdown(f"- **{name}**: ${old:,.0f} → ${new:,.0f} *({sign}${delta:,.0f})*")
            else:
                st.markdown(f"- **{name}**: {old} → {new}")
        st.markdown("---")
    else:
        st.caption("No changes yet.")

    _ai_provider    = config.get("ai_provider", "anthropic")
    _ai_key         = api_keys.get(_ai_provider, "") or api_keys.get("anthropic", "")
    _provider_label = "Claude" if _ai_provider == "anthropic" else "GPT-4o"

    if st.button(f"Analyze Changes with {_provider_label}", type="primary",
                 disabled=not changed_fields, use_container_width=True):
        new_profile = dict(profile)
        new_profile["total_existing_portfolio"]  = new_401k + new_msft + new_robinhood
        new_profile["recession_reserve_amount"]  = new_recession_reserve
        new_profile["risk_tolerance"]            = new_risk
        new_profile["total_capital_to_deploy"]   = new_weekly_deploy * config.get("plan", {}).get("total_weeks", 36)

        for h in new_profile.get("existing_holdings", []):
            if   h.get("account") == "401k":      h["estimated_value"]       = new_401k
            elif h.get("ticker")  == "MSFT":       h["estimated_value"]       = new_msft
            elif h.get("account") == "Robinhood":  h["total_estimated_value"] = new_robinhood

        with st.spinner(f"Analyzing with {_provider_label}..."):
            proposed = adaptive.analyze_profile_changes(
                old_profile=profile, new_profile=new_profile,
                current_config=config, api_key=_ai_key, provider=_ai_provider,
            )

        st.session_state["proposed_changes"] = proposed
        st.session_state["new_profile"]      = new_profile

    if "proposed_changes" in st.session_state:
        proposed = st.session_state["proposed_changes"]
        st.subheader("Proposed Adjustments")
        st.markdown(proposed.get("summary", ""))

        for change in proposed.get("changes", []):
            if change.get("changed"):
                st.success(f"**{change['field']}**: {change['old_value']} → {change['new_value']}  \n_{change.get('reason', '')}_")
            else:
                st.caption(f"Unchanged: {change['field']} — {change.get('reason', '')}")

        for w in proposed.get("concentration_warnings", []):
            st.warning(f"⚠️ {w}")

        col_apply, col_dismiss = st.columns(2)
        with col_apply:
            if st.button("✓  Apply Changes", type="primary", use_container_width=True):
                new_config  = adaptive.apply_proposed_changes(proposed, config)
                backup_path = adaptive.backup_config(str(CONFIG_PATH))
                adaptive.save_updated_config(new_config, str(CONFIG_PATH))

                import yaml as _yaml
                with open(PROFILE_PATH, "w") as f:
                    _yaml.dump(st.session_state["new_profile"], f, default_flow_style=False)

                del st.session_state["proposed_changes"]
                st.cache_data.clear()
                st.success(f"Plan updated. Backup: `{Path(backup_path).name}`")
                st.rerun()

        with col_dismiss:
            if st.button("✕  Dismiss", use_container_width=True):
                del st.session_state["proposed_changes"]
                st.rerun()


# ── Auto-refresh ──────────────────────────────────────────────────────────────
if page != "Settings" and "proposed_changes" not in st.session_state:
    refresh_seconds = config.get("dashboard", {}).get("auto_refresh_seconds", 300)
    st.components.v1.html(
        f"<script>setTimeout(function(){{window.parent.location.reload();}},{refresh_seconds * 1000});</script>",
        height=0,
    )

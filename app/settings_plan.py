"""
app/settings_plan.py — Smart Plan Calculator settings module.

Exports a single callable: render_plan_settings(config, profile)
Drop this in place of the "Plan Timeline" section in the Settings page.
"""
import streamlit as st
import yaml
from pathlib import Path
from datetime import date, timedelta

CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"

# ── Timeframe presets ─────────────────────────────────────────────────────────
_PRESETS: list[tuple[str, int]] = [
    ("6 months",  26),
    ("9 months",  39),
    ("12 months", 52),
    ("18 months", 78),
]
_PRESET_LABELS  = [p[0] for p in _PRESETS] + ["Custom"]
_PRESET_WEEKS   = {p[0]: p[1] for p in _PRESETS}
_WEEKS_TO_LABEL = {p[1]: p[0] for p in _PRESETS}


def _reserve_suggestion(total_capital: float, risk_tolerance: str) -> int:
    """Return the recommended recession reserve rounded to the nearest $1,000."""
    pct_map = {
        "conservative":       0.200,
        "moderate":           0.125,
        "moderate-aggressive": 0.100,
        "aggressive":         0.075,
    }
    pct = pct_map.get(risk_tolerance, 0.125)
    raw = total_capital * pct
    return int(round(raw / 1000) * 1000)


def _fmt_end_date(today: date, total_weeks: int) -> str:
    """Format plan end date as '12 May 2027'."""
    end = today + timedelta(weeks=total_weeks)
    return end.strftime("%-d %B %Y")


def _summary_card_html(weekly_amount: float, end_date_str: str) -> str:
    """Return the styled dark summary card as an HTML string."""
    weekly_fmt = f"${weekly_amount:,.0f}"
    return f"""
<div style="
    background: rgba(99,102,241,0.08);
    border: 1px solid rgba(99,102,241,0.25);
    border-radius: 12px;
    padding: 16px 20px;
    margin-top: 4px;
    margin-bottom: 4px;
">
    <div style="
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1px;
        text-transform: uppercase;
        opacity: 0.38;
        margin-bottom: 10px;
    ">Computed Deployment Summary</div>
    <div style="display: flex; align-items: flex-end; gap: 28px; flex-wrap: wrap;">
        <div>
            <div style="
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1px;
                text-transform: uppercase;
                opacity: 0.38;
                margin-bottom: 4px;
            ">Weekly Deployment</div>
            <div style="
                font-size: 28px;
                font-weight: 700;
                color: #a5b4fc;
                letter-spacing: -0.5px;
                line-height: 1;
            ">{weekly_fmt}</div>
        </div>
        <div>
            <div style="
                font-size: 10px;
                font-weight: 700;
                letter-spacing: 1px;
                text-transform: uppercase;
                opacity: 0.38;
                margin-bottom: 4px;
            ">Plan End Date</div>
            <div style="
                font-size: 22px;
                font-weight: 700;
                letter-spacing: -0.3px;
                line-height: 1;
            ">{end_date_str}</div>
        </div>
    </div>
</div>
"""


def _deployable_html(deployable: float) -> str:
    """Read-only styled display for Deployable Capital."""
    return f"""
<div style="
    background: rgba(255,255,255,0.025);
    border: 1px solid rgba(255,255,255,0.07);
    border-radius: 8px;
    padding: 10px 14px;
    margin-top: 28px;
">
    <div style="
        font-size: 10px;
        font-weight: 700;
        letter-spacing: 1px;
        text-transform: uppercase;
        opacity: 0.38;
        margin-bottom: 6px;
    ">Deployable Capital</div>
    <div style="
        font-size: 22px;
        font-weight: 700;
        letter-spacing: -0.3px;
        color: #a5b4fc;
    ">${deployable:,.0f}</div>
    <div style="font-size: 11px; opacity: 0.35; margin-top: 4px;">
        Total capital minus recession reserve
    </div>
</div>
"""


def render_plan_settings(config: dict, profile: dict) -> None:
    """
    Render the Smart Plan Calculator section inside the Settings page.
    Call this in place of the existing "Plan Timeline" st.form block.
    """
    plan = config.get("plan", {})
    risk_tolerance = profile.get("risk_tolerance", "moderate-aggressive")

    # ── Derive current values from config ─────────────────────────────────────
    cfg_total_capital = int(
        plan.get("total_capital")
        or plan.get("weekly_base_amount", 10000) * plan.get("total_weeks", 36)
    )

    # Recession reserve: prefer existing config value, else suggest from risk
    cfg_recession_reserve = plan.get("recession_reserve")
    if cfg_recession_reserve is not None:
        default_reserve = int(cfg_recession_reserve)
    else:
        default_reserve = _reserve_suggestion(cfg_total_capital, risk_tolerance)

    cfg_total_weeks = int(plan.get("total_weeks", 36))

    start_date_str = plan.get("start_date")
    try:
        cfg_start_date = date.fromisoformat(str(start_date_str)) if start_date_str else date.today()
    except (ValueError, TypeError):
        cfg_start_date = date.today()

    # Detect matching preset label
    current_preset = _WEEKS_TO_LABEL.get(cfg_total_weeks, "Custom")

    # ── Form ──────────────────────────────────────────────────────────────────
    with st.form("plan_setup_form"):

        # ── Row 1: Capital inputs ─────────────────────────────────────────────
        st.markdown(
            '<div class="section-label">Capital</div>',
            unsafe_allow_html=True,
        )
        cap_col, res_col, dep_col = st.columns(3)

        with cap_col:
            total_capital = st.number_input(
                "Total Capital ($)",
                value=cfg_total_capital,
                min_value=0,
                step=5000,
                help="Total capital allocated to this investment plan, including recession reserve.",
            )

        with res_col:
            recession_reserve = st.number_input(
                "Recession Reserve ($)",
                value=default_reserve,
                min_value=0,
                step=1000,
                help=(
                    f"Held in SGOV until a recession trigger fires. "
                    f"Suggested {int(_reserve_suggestion(total_capital, risk_tolerance) / total_capital * 100) if total_capital else 0}% "
                    f"for your '{risk_tolerance}' risk profile."
                ),
            )

        with dep_col:
            deployable = max(0.0, float(total_capital) - float(recession_reserve))
            st.markdown(
                _deployable_html(deployable),
                unsafe_allow_html=True,
            )

        st.markdown("<div style='margin-top: 8px;'></div>", unsafe_allow_html=True)

        # ── Row 2: Timeframe presets ──────────────────────────────────────────
        st.markdown(
            '<div class="section-label" style="margin-top: 16px;">Timeframe</div>',
            unsafe_allow_html=True,
        )

        preset_choice = st.radio(
            "Duration preset",
            options=_PRESET_LABELS,
            index=_PRESET_LABELS.index(current_preset),
            horizontal=True,
            label_visibility="collapsed",
        )

        if preset_choice == "Custom":
            total_weeks = st.number_input(
                "Custom weeks",
                value=cfg_total_weeks,
                min_value=4,
                max_value=156,
                step=1,
                help="Number of weeks in your plan (4 – 156).",
            )
        else:
            total_weeks = _PRESET_WEEKS[preset_choice]
            st.caption(f"Fixed at **{total_weeks} weeks** for the {preset_choice} preset.")

        # ── Row 3: Computed summary card ──────────────────────────────────────
        weekly_deploy = deployable / max(1, int(total_weeks))
        today = date.today()
        end_date_str = _fmt_end_date(today, int(total_weeks))

        st.markdown(
            _summary_card_html(weekly_deploy, end_date_str),
            unsafe_allow_html=True,
        )

        # ── Row 4: Start date ─────────────────────────────────────────────────
        st.markdown(
            '<div class="section-label" style="margin-top: 16px;">Start Date</div>',
            unsafe_allow_html=True,
        )
        new_start = st.date_input(
            "Week 1 start date",
            value=cfg_start_date,
            help="The Monday your plan began. Week numbers auto-calculate from this date.",
        )
        st.caption("Week numbers count from this date automatically.")

        # ── Submit ────────────────────────────────────────────────────────────
        submitted = st.form_submit_button("Save Plan", type="primary")

    # ── Persist on submit (outside form to avoid widget conflict) ─────────────
    if submitted:
        _total_weeks_int  = int(total_weeks)
        _total_capital_int = int(total_capital)
        _recession_reserve_int = int(recession_reserve)
        _deployable = max(0, _total_capital_int - _recession_reserve_int)
        _weekly_base = int(_deployable / max(1, _total_weeks_int))

        with open(CONFIG_PATH) as f:
            cfg = yaml.safe_load(f)

        cfg.setdefault("plan", {})
        cfg["plan"]["total_capital"]      = _total_capital_int
        cfg["plan"]["recession_reserve"]  = _recession_reserve_int
        cfg["plan"]["weekly_base_amount"] = _weekly_base
        cfg["plan"]["total_weeks"]        = _total_weeks_int
        cfg["plan"]["start_date"]         = new_start.isoformat()

        with open(CONFIG_PATH, "w") as f:
            yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True)

        st.cache_data.clear()
        st.success(
            f"Plan saved — ${_weekly_base:,}/week over {_total_weeks_int} weeks "
            f"(ends {end_date_str}). Recession reserve: ${_recession_reserve_int:,}."
        )

    # ── Current week info (shown after form) ──────────────────────────────────
    from signals.portfolio import calculate_current_week
    wk = calculate_current_week(config)
    st.caption(
        f"Currently on Week {wk} of {config.get('plan', {}).get('total_weeks', 36)}"
    )

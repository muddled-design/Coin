"""
app/settings_signals.py — Settings sections for Signal Thresholds and Alerts & Schedule.

Exports:
    render_signals_settings(config: dict) -> None
    render_alerts_settings(config: dict) -> None

Both functions read from and write to config.yaml via CONFIG_PATH.
"""

import streamlit as st
import yaml
import pandas as pd
from pathlib import Path

CONFIG_PATH = Path(__file__).parent.parent / "config.yaml"

# ── Internal helpers ──────────────────────────────────────────────────────────

def _load_and_patch(config: dict) -> dict:
    """Re-read config.yaml from disk and return it, falling back to the passed config."""
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return yaml.safe_load(f) or {}
    return config


def _save_config(cfg: dict) -> None:
    with open(CONFIG_PATH, "w") as f:
        yaml.dump(cfg, f, default_flow_style=False, allow_unicode=True)


def _section_label(text: str) -> None:
    st.markdown(
        f'<div class="section-label">{text}</div>',
        unsafe_allow_html=True,
    )


def _amber_card(content_html: str) -> str:
    return (
        '<div style="background:rgba(245,158,11,0.07);'
        'border:1px solid rgba(245,158,11,0.25);'
        'border-radius:12px;padding:16px 18px;">'
        f"{content_html}"
        "</div>"
    )


# ── Public: Signals settings ──────────────────────────────────────────────────

def render_signals_settings(config: dict) -> None:
    """
    Renders two sub-sections under Settings:
      A. Dip Tiers (editable table via st.data_editor)
      B. Recession Trigger Thresholds (3 styled amber cards)
    Saves both to config.yaml on submit.
    """
    st.markdown("### Signal Thresholds")
    st.caption("Tune when dip multipliers and recession triggers fire.")

    # ── Part A — Dip Tiers ────────────────────────────────────────────────────
    _section_label("Dip Tiers")

    raw_tiers = config.get("dip_tiers", [])
    tiers_df = pd.DataFrame(
        [
            {
                "Tier Name":   t.get("label", ""),
                "Min Drop %":  float(t.get("min_drop", 0.0)),
                "Max Drop %":  float(t.get("max_drop", 0.0)),
                "Multiplier":  float(t.get("multiplier", 1.0)),
            }
            for t in raw_tiers
        ]
    )

    with st.form("signals_settings_form"):
        edited_tiers = st.data_editor(
            tiers_df,
            use_container_width=True,
            num_rows="dynamic",
            column_config={
                "Tier Name": st.column_config.TextColumn(
                    "Tier Name",
                    help="Label shown in reports and dashboard (e.g. 'Minor dip')",
                    width="medium",
                ),
                "Min Drop %": st.column_config.NumberColumn(
                    "Min Drop %",
                    help="Minimum S&P 500 weekly drop magnitude to enter this tier",
                    format="%.1f",
                    step=0.1,
                    min_value=0.0,
                ),
                "Max Drop %": st.column_config.NumberColumn(
                    "Max Drop %",
                    help="Maximum S&P 500 weekly drop magnitude for this tier (use 999 for open-ended)",
                    format="%.1f",
                    step=0.1,
                    min_value=0.0,
                ),
                "Multiplier": st.column_config.NumberColumn(
                    "Multiplier",
                    help="Weekly base amount is multiplied by this value when the tier fires",
                    format="%.1f",
                    step=0.1,
                    min_value=1.0,
                    max_value=5.0,
                ),
            },
            hide_index=True,
            key="dip_tier_editor",
        )

        # Dip tier preview
        weekly_base = config.get("plan", {}).get("weekly_base_amount", 10000)
        sp500_approx = 5_500  # approximate S&P 500 level for illustration

        if not edited_tiers.empty:
            preview_row = edited_tiers.iloc[-1]  # last tier = largest drop
            preview_tier = str(preview_row["Tier Name"])
            preview_drop = float(preview_row["Min Drop %"])
            preview_mult = float(preview_row["Multiplier"])
            preview_deploy = int(weekly_base * preview_mult)
            st.markdown(
                f'<div style="margin:10px 0 6px 0;font-size:13px;color:rgba(255,255,255,0.6);">'
                f"At current S&amp;P 500 level (~{sp500_approx:,}), "
                f"a <strong>{preview_drop:.1f}%</strong> drop triggers "
                f"<strong>{preview_tier}</strong> "
                f"→ deploy <strong>{preview_mult:.1f}&times;</strong> your weekly base "
                f"(<strong>${preview_deploy:,.0f}</strong>)."
                f"</div>",
                unsafe_allow_html=True,
            )

        st.markdown(
            '<div style="font-size:12px;color:rgba(255,255,255,0.35);margin-bottom:16px;">'
            "Changes take effect on the next weekly report run."
            "</div>",
            unsafe_allow_html=True,
        )

        st.divider()

        # ── Part B — Recession Trigger Thresholds ─────────────────────────────
        _section_label("Recession Trigger Thresholds")

        rt_cfg = config.get("recession_triggers", {})
        unemp_default  = float(rt_cfg.get("unemployment", {}).get("threshold", 4.8))
        dd_default     = float(rt_cfg.get("market_drawdown", {}).get("threshold_pct", -20.0))
        yc_uninv_default = bool(rt_cfg.get("yield_curve", {}).get("alert_on_uninversion", True))

        col1, col2, col3 = st.columns(3)

        with col1:
            st.markdown(
                _amber_card(
                    '<div style="font-size:10px;font-weight:800;letter-spacing:1.2px;'
                    'text-transform:uppercase;opacity:0.5;margin-bottom:10px;">'
                    "Unemployment</div>"
                ),
                unsafe_allow_html=True,
            )
            new_unemp = st.number_input(
                "Threshold %",
                value=unemp_default,
                min_value=0.0,
                max_value=20.0,
                step=0.1,
                format="%.1f",
                help="Trigger fires when unemployment exceeds this rate",
                key="sig_unemp_threshold",
            )
            st.caption("Trigger fires when unemployment exceeds this rate.")

        with col2:
            st.markdown(
                _amber_card(
                    '<div style="font-size:10px;font-weight:800;letter-spacing:1.2px;'
                    'text-transform:uppercase;opacity:0.5;margin-bottom:10px;">'
                    "Market Drawdown</div>"
                ),
                unsafe_allow_html=True,
            )
            new_dd = st.number_input(
                "Threshold %",
                value=dd_default,
                min_value=-99.0,
                max_value=0.0,
                step=1.0,
                format="%.1f",
                help="Enter as a negative number (e.g. -20.0). Trigger fires when S&P 500 drops this far from its 52-week high.",
                key="sig_dd_threshold",
            )
            st.caption("Enter as negative number (e.g. -20.0). Fires when S&P 500 drops this far from its 52-week high.")

        with col3:
            st.markdown(
                _amber_card(
                    '<div style="font-size:10px;font-weight:800;letter-spacing:1.2px;'
                    'text-transform:uppercase;opacity:0.5;margin-bottom:10px;">'
                    "Yield Curve</div>"
                ),
                unsafe_allow_html=True,
            )
            new_yc_uninv = st.checkbox(
                "Alert on uninversion",
                value=yc_uninv_default,
                help="Trigger fires when yield curve uninverts after 60+ inverted days",
                key="sig_yc_uninversion",
            )
            st.caption("Trigger fires when yield curve uninverts after 60+ inverted days.")
            st.info(
                "This trigger cannot be tuned — it's based on historical inversion duration.",
                icon="ℹ️",
            )

        # ── Save ──────────────────────────────────────────────────────────────
        if st.form_submit_button("Save Signal Settings", type="primary"):
            # Rebuild dip_tiers list from edited DataFrame
            new_tiers = []
            for _, row in edited_tiers.iterrows():
                new_tiers.append(
                    {
                        "label":      str(row["Tier Name"]),
                        "min_drop":   round(float(row["Min Drop %"]), 2),
                        "max_drop":   round(float(row["Max Drop %"]), 2),
                        "multiplier": round(float(row["Multiplier"]), 2),
                    }
                )

            cfg = _load_and_patch(config)
            cfg["dip_tiers"] = new_tiers
            cfg.setdefault("recession_triggers", {})
            cfg["recession_triggers"].setdefault("unemployment", {})["threshold"] = round(float(new_unemp), 2)
            cfg["recession_triggers"].setdefault("market_drawdown", {})["threshold_pct"] = round(float(new_dd), 2)
            cfg["recession_triggers"].setdefault("yield_curve", {})["alert_on_uninversion"] = bool(new_yc_uninv)

            _save_config(cfg)
            st.cache_data.clear()
            st.success(
                f"Signal settings saved — {len(new_tiers)} dip tier(s), "
                f"unemployment threshold {new_unemp:.1f}%, "
                f"drawdown threshold {new_dd:.1f}%."
            )
            st.rerun()


# ── Public: Alerts settings ───────────────────────────────────────────────────

def render_alerts_settings(config: dict) -> None:
    """
    Renders the Alerts & Schedule section under Settings:
      A. Schedule times (daily check, EOD check, weekly report)
      B. Notification level descriptions (GREEN / AMBER / RED)
      C. Sell signal urgency filter
    Saves all to config.yaml on submit.
    """
    st.markdown("### Alerts & Schedule")
    st.caption("Control when Coin checks the market and sends notifications.")

    alerts_cfg      = config.get("alerts", {})
    menubar_cfg     = alerts_cfg.get("menubar_colors", {})

    # Defaults
    daily_default   = alerts_cfg.get("daily_check_time",   "09:30")
    eod_default     = alerts_cfg.get("eod_check_time",     "15:30")
    weekly_default  = alerts_cfg.get("weekly_report_time", "08:00")
    green_default   = menubar_cfg.get("green", "All clear — deploy normally")
    amber_default   = menubar_cfg.get("amber", "Watch signals elevated — review dashboard")
    red_default     = menubar_cfg.get("red",   "Action required — see report")
    urgency_options = ["HIGH only", "HIGH and MEDIUM", "All signals"]
    urgency_default = alerts_cfg.get("sell_notify_urgency", "HIGH only")
    urgency_index   = urgency_options.index(urgency_default) if urgency_default in urgency_options else 0

    with st.form("alerts_settings_form"):

        # ── Part A — Schedule ─────────────────────────────────────────────────
        _section_label("Schedule")

        col1, col2, col3 = st.columns(3)

        with col1:
            new_daily = st.text_input(
                "Daily market check time",
                value=daily_default,
                placeholder="HH:MM",
                help="Runs Mon–Fri. Evaluates macro signals, sell signals, and price snapshots.",
                key="alert_daily_time",
            )

        with col2:
            new_eod = st.text_input(
                "End-of-day watch check",
                value=eod_default,
                placeholder="HH:MM",
                help="30 min before close. Sends 'Watch Tomorrow' digest notification.",
                key="alert_eod_time",
            )

        with col3:
            new_weekly = st.text_input(
                "Weekly report time",
                value=weekly_default,
                placeholder="HH:MM",
                help="Runs every Monday. Generates the full weekly AI report.",
                key="alert_weekly_time",
            )

        st.divider()

        # ── Part B — Notification levels ──────────────────────────────────────
        _section_label("Notification Level Descriptions")

        nc1, nc2, nc3 = st.columns(3)

        with nc1:
            st.markdown(
                '<div style="background:rgba(34,197,94,0.08);'
                'border:1px solid rgba(34,197,94,0.25);'
                'border-radius:12px;padding:12px 14px 4px 14px;margin-bottom:8px;">'
                '<div style="font-size:10px;font-weight:800;letter-spacing:1.2px;'
                'text-transform:uppercase;color:#22c55e;opacity:0.75;margin-bottom:6px;">'
                "GREEN</div></div>",
                unsafe_allow_html=True,
            )
            new_green = st.text_input(
                "GREEN description",
                value=green_default,
                label_visibility="collapsed",
                help="Text shown in menubar tooltip when alert level is GREEN",
                key="alert_green_desc",
            )

        with nc2:
            st.markdown(
                '<div style="background:rgba(245,158,11,0.08);'
                'border:1px solid rgba(245,158,11,0.25);'
                'border-radius:12px;padding:12px 14px 4px 14px;margin-bottom:8px;">'
                '<div style="font-size:10px;font-weight:800;letter-spacing:1.2px;'
                'text-transform:uppercase;color:#f59e0b;opacity:0.75;margin-bottom:6px;">'
                "AMBER</div></div>",
                unsafe_allow_html=True,
            )
            new_amber = st.text_input(
                "AMBER description",
                value=amber_default,
                label_visibility="collapsed",
                help="Text shown in menubar tooltip when alert level is AMBER",
                key="alert_amber_desc",
            )

        with nc3:
            st.markdown(
                '<div style="background:rgba(239,68,68,0.08);'
                'border:1px solid rgba(239,68,68,0.25);'
                'border-radius:12px;padding:12px 14px 4px 14px;margin-bottom:8px;">'
                '<div style="font-size:10px;font-weight:800;letter-spacing:1.2px;'
                'text-transform:uppercase;color:#ef4444;opacity:0.75;margin-bottom:6px;">'
                "RED</div></div>",
                unsafe_allow_html=True,
            )
            new_red = st.text_input(
                "RED description",
                value=red_default,
                label_visibility="collapsed",
                help="Text shown in menubar tooltip when alert level is RED",
                key="alert_red_desc",
            )

        st.divider()

        # ── Part C — Sell signal urgency ──────────────────────────────────────
        _section_label("Sell Signal Notifications")

        new_urgency = st.radio(
            "Only notify for sell signals with urgency:",
            options=urgency_options,
            index=urgency_index,
            horizontal=True,
            help="Controls which sell/reduce/trim signals trigger a macOS notification",
            key="alert_sell_urgency",
        )

        # ── Save ──────────────────────────────────────────────────────────────
        if st.form_submit_button("Save Alert Settings", type="primary"):
            # Validate HH:MM format
            import re
            _hhmm = re.compile(r"^\d{1,2}:\d{2}$")
            errors = []
            for label, val in [
                ("Daily check time", new_daily),
                ("EOD check time",   new_eod),
                ("Weekly report time", new_weekly),
            ]:
                if not _hhmm.match(val.strip()):
                    errors.append(f"{label} must be HH:MM format (got '{val}').")

            if errors:
                for err in errors:
                    st.error(err)
            else:
                cfg = _load_and_patch(config)
                cfg.setdefault("alerts", {})
                cfg["alerts"]["daily_check_time"]   = new_daily.strip()
                cfg["alerts"]["eod_check_time"]     = new_eod.strip()
                cfg["alerts"]["weekly_report_time"] = new_weekly.strip()
                cfg["alerts"].setdefault("menubar_colors", {})
                cfg["alerts"]["menubar_colors"]["green"] = new_green.strip()
                cfg["alerts"]["menubar_colors"]["amber"] = new_amber.strip()
                cfg["alerts"]["menubar_colors"]["red"]   = new_red.strip()
                cfg["alerts"]["sell_notify_urgency"]     = new_urgency

                _save_config(cfg)
                st.cache_data.clear()
                st.success(
                    f"Alert settings saved — daily check {new_daily}, "
                    f"EOD check {new_eod}, weekly report {new_weekly}."
                )
                st.warning(
                    "Restart the app for schedule changes to take effect.",
                    icon="⚠️",
                )
                st.rerun()

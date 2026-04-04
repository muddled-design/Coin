"""
app/settings_holdings.py — Generic Holdings Editor for the Settings page.

Exports render_holdings_settings(config, profile) — call this inside the
Settings > Financial Profile section instead of the old hardcoded inputs.
"""
import streamlit as st
import yaml
import pandas as pd
from pathlib import Path

CONFIG_PATH  = Path(__file__).parent.parent / "config.yaml"
PROFILE_PATH = Path(__file__).parent.parent / "profile.yaml"

_ACCOUNT_TYPES = ["401k", "Brokerage", "IRA", "Roth IRA", "Other"]
_RISK_OPTIONS   = ["conservative", "moderate", "moderate-aggressive", "aggressive"]
_CONCERN_OPTIONS = ["low", "medium", "high"]


# ── Helpers ────────────────────────────────────────────────────────────────────

def _holdings_to_df(holdings: list) -> pd.DataFrame:
    """Convert profile existing_holdings list → editor-friendly DataFrame."""
    rows = []
    for h in holdings:
        # Derive a display name: prefer 'account', fall back to 'ticker'
        name = h.get("account") or h.get("ticker") or ""

        # Derive estimated value: handle both per-holding and total_estimated_value
        value = (
            h.get("estimated_value")
            or h.get("total_estimated_value")
            or 0
        )
        try:
            value = int(value or 0)
        except (TypeError, ValueError):
            value = 0

        # Derive account type by matching display name to known types
        raw_name_lower = name.lower().replace(" ", "").replace("-", "")
        account_type = "Other"
        for t in _ACCOUNT_TYPES:
            if t.lower().replace(" ", "").replace("-", "") in raw_name_lower or raw_name_lower in t.lower().replace(" ", "").replace("-", ""):
                account_type = t
                break

        notes = h.get("notes") or h.get("primary_exposure") or ""

        rows.append({
            "Account / Name": name,
            "Type":           account_type,
            "Estimated Value ($)": value,
            "Notes":          notes,
        })

    if not rows:
        rows.append({
            "Account / Name": "",
            "Type":           "Brokerage",
            "Estimated Value ($)": 0,
            "Notes":          "",
        })

    return pd.DataFrame(rows)


def _df_to_holdings(df: pd.DataFrame) -> list:
    """Convert editor DataFrame back to a holdings list for profile.yaml."""
    holdings = []
    for _, row in df.iterrows():
        name  = str(row.get("Account / Name", "")).strip()
        value = int(row.get("Estimated Value ($)", 0) or 0)
        if not name:
            continue
        holdings.append({
            "account":         name,
            "estimated_value": value,
            "notes":           str(row.get("Notes", "") or "").strip() or None,
        })
    return holdings


def _save_profile(profile: dict) -> None:
    with open(PROFILE_PATH, "w") as f:
        yaml.dump(profile, f, default_flow_style=False, allow_unicode=True)
    st.cache_data.clear()


def _fmt_dollar(n: int) -> str:
    return f"${n:,.0f}"


# ── Main renderer ─────────────────────────────────────────────────────────────

def render_holdings_settings(config: dict, profile: dict) -> None:
    """
    Render the Financial Profile section of the Settings page.
    Replaces the old hardcoded 401k / MSFT / Robinhood inputs with a
    fully dynamic, editable holdings table plus risk & concentration controls.
    """
    st.markdown("### Financial Profile")
    st.caption("Your current holdings and risk parameters.")

    api_keys      = config.get("api_keys", {})
    ai_provider   = config.get("ai_provider", "anthropic")
    ai_key        = api_keys.get(ai_provider, "") or api_keys.get("anthropic", "")
    provider_label = "Claude" if ai_provider == "anthropic" else "GPT-4o"

    # Snapshot of what's on disk so we can detect changes later
    original_profile = dict(profile)

    # ── Part A — Holdings Table ────────────────────────────────────────────────
    st.markdown("#### Holdings")

    holdings_df = _holdings_to_df(profile.get("existing_holdings", []))
    profile_total = int(profile.get("total_existing_portfolio", 0) or 0)

    edited_df = st.data_editor(
        holdings_df,
        num_rows="dynamic",
        use_container_width=True,
        column_config={
            "Account / Name": st.column_config.TextColumn(
                "Account / Name",
                help="Name of the account or ticker (e.g. 401k, Robinhood, MSFT)",
                max_chars=80,
            ),
            "Type": st.column_config.SelectboxColumn(
                "Type",
                options=_ACCOUNT_TYPES,
                help="Account type",
                required=True,
            ),
            "Estimated Value ($)": st.column_config.NumberColumn(
                "Estimated Value ($)",
                format="$%d",
                min_value=0,
                step=100,
                help="Current estimated value in dollars",
            ),
            "Notes": st.column_config.TextColumn(
                "Notes",
                help="Optional — exposure notes, primary holdings, etc.",
                max_chars=200,
            ),
        },
        key="holdings_data_editor",
    )

    # Total row
    try:
        holdings_total = int(edited_df["Estimated Value ($)"].fillna(0).sum())
    except Exception:
        holdings_total = 0

    total_mismatch = (holdings_total != profile_total and profile_total > 0)
    mismatch_icon  = " ⚠" if total_mismatch else ""

    st.markdown(
        f"""
        <div style="
            background: rgba(255,255,255,0.03);
            border: 1px solid rgba(255,255,255,0.08);
            border-radius: 10px;
            padding: 12px 18px;
            display: flex;
            align-items: center;
            justify-content: space-between;
            margin-top: 6px;
            margin-bottom: 4px;
        ">
            <span style="font-size:11px; font-weight:700; letter-spacing:1px;
                         text-transform:uppercase; opacity:0.4;">
                Holdings Total{mismatch_icon}
            </span>
            <span style="font-size:22px; font-weight:700; letter-spacing:-0.4px;">
                {_fmt_dollar(holdings_total)}
            </span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    if total_mismatch:
        st.caption(
            f"Profile total is {_fmt_dollar(profile_total)} — "
            "save to sync, or adjust rows above."
        )

    st.divider()

    # ── Part B — Plan Parameters ───────────────────────────────────────────────
    st.markdown("#### Plan Parameters")
    st.caption("Secondary — the Smart Plan Calculator is the primary place to configure these.")

    cur_weekly  = int(config.get("plan", {}).get("weekly_base_amount", 10000) or 10000)
    cur_reserve = int(profile.get("recession_reserve_amount", 30000) or 30000)

    col_b1, col_b2 = st.columns(2)
    with col_b1:
        new_weekly = st.number_input(
            "Weekly deploy amount ($)",
            value=cur_weekly,
            step=500,
            min_value=0,
            key="fp_weekly_deploy",
        )
    with col_b2:
        new_reserve = st.number_input(
            "Recession reserve ($)",
            value=cur_reserve,
            step=1000,
            min_value=0,
            key="fp_recession_reserve",
        )

    st.divider()

    # ── Part C — Risk Parameters ───────────────────────────────────────────────
    st.markdown("#### Risk Parameters")

    cur_risk    = profile.get("risk_tolerance", "moderate-aggressive")
    cur_horizon = int(profile.get("investment_horizon_years", 10) or 10)
    cur_concern = profile.get("recession_concern_level", "medium")

    col_c1, col_c2, col_c3 = st.columns(3)
    with col_c1:
        new_risk = st.selectbox(
            "Risk tolerance",
            _RISK_OPTIONS,
            index=_RISK_OPTIONS.index(cur_risk) if cur_risk in _RISK_OPTIONS else 2,
            key="fp_risk_tolerance",
        )
    with col_c2:
        new_horizon = st.number_input(
            "Investment horizon (years)",
            value=cur_horizon,
            min_value=1,
            max_value=40,
            step=1,
            key="fp_horizon",
        )
    with col_c3:
        new_concern = st.selectbox(
            "Recession concern",
            _CONCERN_OPTIONS,
            index=_CONCERN_OPTIONS.index(cur_concern) if cur_concern in _CONCERN_OPTIONS else 1,
            key="fp_recession_concern",
        )

    st.divider()

    # ── Part D — Concentration Limits ─────────────────────────────────────────
    st.markdown(
        """
        <div style="
            background: rgba(245,158,11,0.06);
            border: 1px solid rgba(245,158,11,0.2);
            border-radius: 12px;
            padding: 16px 20px;
            margin-bottom: 16px;
        ">
            <div style="font-size:11px; font-weight:800; letter-spacing:1px;
                        text-transform:uppercase; color:rgba(245,158,11,0.8);
                        margin-bottom:4px;">
                Concentration Limits
            </div>
        """,
        unsafe_allow_html=True,
    )

    cur_max_stock  = int(profile.get("max_single_stock_pct", 15) or 15)
    cur_max_sector = int(profile.get("max_sector_pct", 35) or 35)
    cur_max_tech   = int(profile.get("max_tech_pct", 40) or 40)

    col_d1, col_d2, col_d3 = st.columns(3)
    with col_d1:
        new_max_stock = st.number_input(
            "Max single stock %",
            value=cur_max_stock,
            min_value=1,
            max_value=100,
            step=1,
            key="fp_max_stock",
        )
    with col_d2:
        new_max_sector = st.number_input(
            "Max sector %",
            value=cur_max_sector,
            min_value=1,
            max_value=100,
            step=1,
            key="fp_max_sector",
        )
    with col_d3:
        new_max_tech = st.number_input(
            "Max tech %",
            value=cur_max_tech,
            min_value=1,
            max_value=100,
            step=1,
            key="fp_max_tech",
        )

    st.markdown("</div>", unsafe_allow_html=True)
    st.caption("Sell signals fire when any holding exceeds these limits.")

    st.divider()

    # ── Part E — Free text + change detection + AI analysis ───────────────────
    free_text = st.text_area(
        "Anything else?",
        placeholder="e.g. 'Got a raise of $20K/year'",
        height=70,
        key="fp_free_text",
    )

    # Build the new profile from current widget values
    new_holdings = _df_to_holdings(edited_df)
    new_total    = holdings_total

    new_profile = dict(original_profile)
    new_profile["existing_holdings"]         = new_holdings
    new_profile["total_existing_portfolio"]  = new_total
    new_profile["recession_reserve_amount"]  = new_reserve
    new_profile["risk_tolerance"]            = new_risk
    new_profile["investment_horizon_years"]  = int(new_horizon)
    new_profile["recession_concern_level"]   = new_concern
    new_profile["max_single_stock_pct"]      = int(new_max_stock)
    new_profile["max_sector_pct"]            = int(new_max_sector)
    new_profile["max_tech_pct"]              = int(new_max_tech)
    new_profile["total_capital_to_deploy"]   = new_weekly * config.get("plan", {}).get("total_weeks", 36)

    # Detect changes
    changed_fields = []

    if new_total != int(original_profile.get("total_existing_portfolio", 0) or 0):
        old_t = int(original_profile.get("total_existing_portfolio", 0) or 0)
        changed_fields.append(("Total portfolio", old_t, new_total, "dollar"))

    if new_weekly != cur_weekly:
        changed_fields.append(("Weekly deploy", cur_weekly, new_weekly, "dollar"))

    if new_reserve != cur_reserve:
        changed_fields.append(("Recession reserve", cur_reserve, new_reserve, "dollar"))

    if new_risk != cur_risk:
        changed_fields.append(("Risk tolerance", cur_risk, new_risk, "text"))

    if int(new_horizon) != cur_horizon:
        changed_fields.append(("Investment horizon", f"{cur_horizon} yrs", f"{int(new_horizon)} yrs", "text"))

    if new_concern != cur_concern:
        changed_fields.append(("Recession concern", cur_concern, new_concern, "text"))

    if int(new_max_stock) != cur_max_stock:
        changed_fields.append(("Max single stock %", f"{cur_max_stock}%", f"{int(new_max_stock)}%", "text"))

    if int(new_max_sector) != cur_max_sector:
        changed_fields.append(("Max sector %", f"{cur_max_sector}%", f"{int(new_max_sector)}%", "text"))

    if int(new_max_tech) != cur_max_tech:
        changed_fields.append(("Max tech %", f"{cur_max_tech}%", f"{int(new_max_tech)}%", "text"))

    if free_text.strip():
        changed_fields.append(("Note", "", free_text.strip(), "text"))

    # ── Change summary ─────────────────────────────────────────────────────────
    if changed_fields:
        st.markdown("---")
        st.markdown("**Review changes before submitting:**")
        for name, old, new, kind in changed_fields:
            if kind == "dollar":
                delta = new - old
                sign  = "+" if delta >= 0 else ""
                st.markdown(f"- **{name}**: {_fmt_dollar(old)} → {_fmt_dollar(new)} *({sign}{_fmt_dollar(delta)})*")
            else:
                st.markdown(f"- **{name}**: {old} → {new}")
        st.markdown("---")
    else:
        st.caption("No changes yet.")

    # ── Action buttons ─────────────────────────────────────────────────────────
    col_ai, col_save = st.columns([3, 1])

    with col_ai:
        if st.button(
            f"Analyze Changes with {provider_label}",
            type="primary",
            disabled=not changed_fields,
            use_container_width=True,
            key="fp_analyze_btn",
        ):
            from signals import adaptive

            with st.spinner(f"Analyzing with {provider_label}..."):
                proposed = adaptive.analyze_profile_changes(
                    old_profile=original_profile,
                    new_profile=new_profile,
                    current_config=config,
                    api_key=ai_key,
                )

            # Also update weekly deploy in config if changed
            if new_weekly != cur_weekly:
                with open(CONFIG_PATH) as f:
                    cfg_disk = yaml.safe_load(f) or {}
                cfg_disk.setdefault("plan", {})["weekly_base_amount"] = new_weekly
                with open(CONFIG_PATH, "w") as f:
                    yaml.dump(cfg_disk, f, default_flow_style=False, allow_unicode=True)

            st.session_state["proposed_changes"] = proposed
            st.session_state["new_profile"]      = new_profile

    with col_save:
        if st.button(
            "Save Profile",
            use_container_width=True,
            key="fp_save_btn",
            disabled=not changed_fields,
        ):
            _save_profile(new_profile)

            # Also persist weekly_base_amount to config if changed
            if new_weekly != cur_weekly:
                with open(CONFIG_PATH) as f:
                    cfg_disk = yaml.safe_load(f) or {}
                cfg_disk.setdefault("plan", {})["weekly_base_amount"] = new_weekly
                with open(CONFIG_PATH, "w") as f:
                    yaml.dump(cfg_disk, f, default_flow_style=False, allow_unicode=True)

            st.success("Profile saved.")
            st.rerun()

    # ── Proposed changes / Apply / Dismiss ────────────────────────────────────
    if "proposed_changes" in st.session_state:
        proposed = st.session_state["proposed_changes"]
        st.subheader("Proposed Adjustments")
        st.markdown(proposed.get("summary", ""))

        for change in proposed.get("changes", []):
            if change.get("changed"):
                st.success(
                    f"**{change['field']}**: {change['old_value']} → {change['new_value']}"
                    f"  \n_{change.get('reason', '')}_"
                )
            else:
                st.caption(f"Unchanged: {change['field']} — {change.get('reason', '')}")

        for w in proposed.get("concentration_warnings", []):
            st.warning(f"⚠️ {w}")

        col_apply, col_dismiss = st.columns(2)
        with col_apply:
            if st.button("✓  Apply Changes", type="primary", use_container_width=True, key="fp_apply_btn"):
                from signals import adaptive

                new_config  = adaptive.apply_proposed_changes(proposed, config)
                backup_path = adaptive.backup_config(str(CONFIG_PATH))
                adaptive.save_updated_config(new_config, str(CONFIG_PATH))

                _save_profile(st.session_state["new_profile"])

                del st.session_state["proposed_changes"]
                st.success(f"Plan updated. Backup: `{Path(backup_path).name}`")
                st.rerun()

        with col_dismiss:
            if st.button("✕  Dismiss", use_container_width=True, key="fp_dismiss_btn"):
                del st.session_state["proposed_changes"]
                st.rerun()

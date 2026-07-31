"""
app/settings_holdings.py — Generic Holdings Editor for the Settings page.

Exports render_holdings_settings(config, profile) — call this inside the
Settings > Financial Profile section instead of the old hardcoded inputs.
"""
from __future__ import annotations
import streamlit as st
import yaml
import pandas as pd
from pathlib import Path

CONFIG_PATH  = Path(__file__).parent.parent / "config.yaml"
PROFILE_PATH = Path(__file__).parent.parent / "profile.yaml"

_ACCOUNT_TYPES = ["401k", "Brokerage", "IRA", "Roth IRA", "Other"]
_RISK_OPTIONS   = ["conservative", "moderate", "moderate-aggressive", "aggressive"]
_CONCERN_COLORS = {"low": ("#22c55e", "rgba(34,197,94,0.12)"), "medium": ("#f59e0b", "rgba(245,158,11,0.12)"), "high": ("#ef4444", "rgba(239,68,68,0.12)")}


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


_TICKER_RE = __import__("re").compile(r'^[A-Z]{1,5}$')


def _is_ticker(name: str) -> bool:
    """True if name looks like a stock/ETF ticker symbol (1-5 uppercase letters)."""
    return bool(_TICKER_RE.match(name.strip()))


def _df_to_holdings(df: pd.DataFrame) -> list:
    """Convert editor DataFrame back to a holdings list for profile.yaml."""
    holdings = []
    for _, row in df.iterrows():
        name  = str(row.get("Account / Name", "")).strip()
        value = int(row.get("Estimated Value ($)", 0) or 0)
        if not name:
            continue
        notes = str(row.get("Notes", "") or "").strip() or None
        if _is_ticker(name):
            holdings.append({
                "ticker":          name.upper(),
                "estimated_value": value,
                "notes":           notes,
            })
        else:
            holdings.append({
                "account":         name,
                "estimated_value": value,
                "notes":           notes,
            })
    return holdings


def _save_profile(profile: dict) -> None:
    with open(PROFILE_PATH, "w") as f:
        yaml.dump(profile, f, default_flow_style=False, allow_unicode=True)
    st.cache_data.clear()


def _fmt_dollar(n: int) -> str:
    return f"${n:,.0f}"


# ── CSV import helpers ─────────────────────────────────────────────────────────

# Maps common brokerage/export column names → our internal column names
_COL_ALIASES: dict[str, list[str]] = {
    "Account / Name": [
        "account", "name", "account name", "account/name", "ticker",
        "symbol", "position", "holding", "description", "label",
        "security", "security name", "asset", "asset name", "fund",
        "investment", "stock", "etf", "instrument",
    ],
    "Type": [
        "type", "account type", "account_type", "category", "acct type",
        "account category", "asset type", "asset class",
    ],
    "Estimated Value ($)": [
        "estimated value", "value", "estimated_value", "balance",
        "market value", "market_value", "amount", "current value",
        "current_value", "total value", "total_value", "mkt value", "$",
        "total", "portfolio value", "account value", "net value",
        "current balance", "market val", "mkt val",
    ],
    "Notes": [
        "notes", "description", "memo", "details", "exposure",
        "primary exposure", "comment", "comments", "note",
    ],
}

# Keywords that strongly suggest a column belongs to a given field (substring match)
_COL_KEYWORDS: dict[str, list[str]] = {
    "Account / Name": ["account", "name", "ticker", "symbol", "security", "holding", "fund"],
    "Estimated Value ($)": ["value", "balance", "amount", "total", "worth"],
    "Type": ["type", "category", "class"],
    "Notes": ["note", "memo", "comment", "description"],
}

_TEMPLATE_DF = pd.DataFrame([
    {"Account / Name": "401k",       "Type": "401k",      "Estimated Value ($)": 0, "Notes": ""},
    {"Account / Name": "Brokerage",  "Type": "Brokerage", "Estimated Value ($)": 0, "Notes": ""},
])


def _guess_account_type(name: str) -> str:
    """Heuristically map an account name to one of our known types."""
    n = name.lower()
    if any(k in n for k in ["401k", "401(k)", "savings plus", "retirement plan"]):
        return "401k"
    if "roth" in n:
        return "Roth IRA"
    if "ira" in n:
        return "IRA"
    if any(k in n for k in ["robinhood", "individual", "brokerage", "tod", "trading"]):
        return "Brokerage"
    if "crypto" in n:
        return "Other"
    return "Other"


# ── Company name → ticker helpers ─────────────────────────────────────────────

# Keywords that indicate a non-tradeable cash or sweep entry
_CASH_KEYWORDS = ("cash", "money market", "sweep", "fdic", "bank deposit",
                  "core position", "settlement", "pending", "interest")

# US exchange codes we trust for equity/ETF/fund results
_US_EXCHANGES = {"NYQ", "NMS", "NGM", "PCX", "ASE", "NAS"}

# Keyword fragments (lowercase) → ticker. Longer/specific entries first.
_NAME_TICKER_MAP: list[tuple[str, str]] = [
    ("amazon",               "AMZN"),
    ("apple",                "AAPL"),
    ("microsoft",            "MSFT"),
    ("nvidia",               "NVDA"),
    ("tesla",                "TSLA"),
    ("alphabet",             "GOOGL"),
    ("google",               "GOOGL"),
    ("meta platforms",       "META"),
    ("facebook",             "META"),
    ("berkshire",            "BRK-B"),
    ("jpmorgan",             "JPM"),
    ("jp morgan",            "JPM"),
    ("barrick",              "GOLD"),
    ("enterprise products",  "EPD"),
    ("invesco mortgage",     "IVR"),
    ("owlet",                "OWLT"),
    ("salesforce",           "CRM"),
    ("starwood property",    "STWD"),
    ("suncor",               "SU"),
    ("peloton",              "PTON"),
    ("exxon",                "XOM"),
    ("chevron",              "CVX"),
    ("vanguard total",       "VTI"),
    ("vanguard s&p",         "VOO"),
    ("vanguard real estate", "VNQ"),
    ("fidelity 500",         "FXAIX"),
    ("fidelity total market","FSKAX"),
    ("fidelity international","FSPSX"),
    ("fidelity large cap",   "FLCAX"),
    ("american funds new world","NEWFX"),
    ("blackrock high yield", "BRHYX"),
    ("columbia dividend",    "GSFTX"),
    ("jpmorgan international","JIEUX"),
    ("principal mid cap",    "PMBPX"),
]


def _is_cash_like(name: str) -> bool:
    """True if the security name represents cash or a cash-equivalent."""
    lower = name.lower()
    return any(kw in lower for kw in _CASH_KEYWORDS)


def _name_to_ticker(name: str) -> str:
    """Check static map. Returns ticker, or '' if not found."""
    lower = name.lower()
    for fragment, ticker in _NAME_TICKER_MAP:
        if fragment and fragment in lower:
            return ticker
    return ""


def _lookup_ticker_yfinance(name: str) -> str:
    """
    Search Yahoo Finance for a ticker matching the security name.
    Prefers US-listed equities, ETFs, and mutual funds.
    Returns ticker string, or '' if not found.
    """
    try:
        import yfinance as yf
        results = yf.Search(name, max_results=5).quotes
        if not results:
            return ""
        # Prefer US-listed equity / ETF / mutual fund
        for r in results:
            if (r.get("exchange", "") in _US_EXCHANGES
                    and r.get("quoteType", "") in ("EQUITY", "ETF", "MUTUALFUND")):
                return r.get("symbol", "")
        # Fallback: first result regardless of exchange
        return results[0].get("symbol", "")
    except Exception:
        return ""


def _parse_quicken_csv(raw_bytes: bytes):
    """
    Parse a Quicken 'Portfolio Value - By Account' CSV export.
    Emits one row per security position (not per account).
    Returns a holdings DataFrame (Account / Name, Type, Estimated Value ($), Notes)
    or None if the file doesn't look like a Quicken export.
    """
    import io

    # utf-8-sig strips the leading BOM automatically
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()

    # Detect Quicken format: find the data header row containing "Market Value"
    header_idx = None
    for i, line in enumerate(lines):
        if "Market Value" in line and "Price" in line:
            header_idx = i
            break
    if header_idx is None:
        return None  # Not a Quicken export

    # Re-parse from the header row downward
    csv_body = "\n".join(lines[header_idx:])
    try:
        df = pd.read_csv(io.StringIO(csv_body), on_bad_lines="skip", thousands=",")
    except Exception:
        return None

    # First column holds the name hierarchy — it may be unnamed
    name_col = df.columns[0]

    # Find the market value column (case-insensitive)
    mv_col = next((c for c in df.columns if "market value" in c.lower()), None)

    # Find a Symbol/Ticker column if present
    sym_col = next(
        (c for c in df.columns if c.strip().lower() in (
            "symbol", "ticker", "sym", "tick", "symb", "security symbol"
        )),
        None,
    )

    rows = []
    current_account = None
    current_account_type = "Other"

    for _, row in df.iterrows():
        raw_name = str(row[name_col] or "")
        # Strip BOM remnants and zero-width spaces
        clean    = raw_name.replace("\ufeff", "").replace("\u200b", "")
        # Normalise full-width comma (，) to regular comma
        clean    = clean.replace("\uff0c", ",")
        stripped = clean.strip()

        if not stripped or stripped.lower() in ("totals", "total", "grand total"):
            continue

        # Account row: no leading whitespace
        if not clean.startswith(" "):
            current_account      = stripped
            current_account_type = _guess_account_type(stripped)
            continue

        # Security / position row
        val = 0.0
        if mv_col:
            try:
                val = float(str(row[mv_col]).replace(",", "").replace("$", "").strip())
                if pd.isna(val):
                    val = 0.0
            except (ValueError, TypeError):
                val = 0.0

        if val <= 0:
            continue

        # Cash / sweep entries — keep as-is, no ticker resolution needed
        if _is_cash_like(stripped):
            rows.append({
                "Account / Name":      "Cash",
                "Type":                current_account_type,
                "Estimated Value ($)": int(val),
                "Notes":               current_account or "",
            })
            continue

        # Resolve ticker: Symbol column → static map → yfinance search → raw name
        ticker = ""
        if sym_col:
            sym_raw = str(row[sym_col] or "").strip()
            if sym_raw and sym_raw.lower() not in ("nan", ""):
                ticker = sym_raw.upper()

        if not ticker:
            ticker = _name_to_ticker(stripped)

        if not ticker and _is_ticker(stripped):
            ticker = stripped.upper()

        if not ticker:
            ticker = _lookup_ticker_yfinance(stripped)

        rows.append({
            "Account / Name":      ticker if ticker else stripped,
            "Type":                current_account_type,
            "Estimated Value ($)": int(val),
            "Notes":               current_account or "",
        })

    if not rows:
        return None

    return pd.DataFrame(rows)


def _match_column(csv_col: str):
    """Return our internal column name that matches a CSV column header, or None."""
    normalized = csv_col.strip().lower().replace("_", " ").replace("-", " ")
    # Exact alias match first
    for internal, aliases in _COL_ALIASES.items():
        if normalized == internal.lower() or normalized in aliases:
            return internal
    # Substring keyword match as fallback
    for internal, keywords in _COL_KEYWORDS.items():
        if any(kw in normalized for kw in keywords):
            return internal
    return None


def _parse_csv_import(uploaded_file):
    """
    Parse an uploaded CSV file into a holdings DataFrame.
    Returns (dataframe, list_of_warnings).
    """
    warnings = []
    df_raw = None

    # Read raw bytes so we can retry with different strategies
    raw_bytes = uploaded_file.read()

    # ── Quicken detection (try first) ─────────────────────────────────────────
    quicken_df = _parse_quicken_csv(raw_bytes)
    if quicken_df is not None:
        warnings.append("Quicken export detected — accounts aggregated by total market value.")
        return quicken_df, warnings

    # Try common separators and engines; skip bad lines to handle brokerage
    # exports that include metadata rows with a different column count.
    for sep in [",", ";", "\t"]:
        for engine in ["python", "c"]:
            try:
                import io
                df_raw = pd.read_csv(
                    io.BytesIO(raw_bytes),
                    sep=sep,
                    engine=engine,
                    on_bad_lines="skip",
                    skip_blank_lines=True,
                    thousands=",",
                )
                if len(df_raw.columns) >= 2:
                    break
            except Exception:
                continue
        if df_raw is not None and len(df_raw.columns) >= 2:
            break

    if df_raw is None or df_raw.empty:
        return pd.DataFrame(), ["Could not parse the CSV. Try downloading the template and using that format."]

    # Build column mapping
    col_map: dict[str, str] = {}
    for csv_col in df_raw.columns:
        matched = _match_column(csv_col)
        if matched and matched not in col_map.values():
            col_map[csv_col] = matched

    if "Account / Name" not in col_map.values():
        detected = ", ".join(f"'{c}'" for c in df_raw.columns[:10])
        return pd.DataFrame(), [
            f"Could not find an account/name column. "
            f"Detected columns: {detected}. "
            f"Rename one of them to 'Account / Name', 'Name', 'Ticker', or 'Symbol'."
        ]

    # Rename matched columns
    df = df_raw.rename(columns=col_map)[list(col_map.values())].copy()

    # Fill missing columns with defaults
    if "Type" not in df.columns:
        df["Type"] = "Other"
        warnings.append("No 'Type' column found — defaulted to 'Other'.")
    if "Estimated Value ($)" not in df.columns:
        df["Estimated Value ($)"] = 0
        warnings.append("No value column found — defaulted to $0.")
    if "Notes" not in df.columns:
        df["Notes"] = ""

    # Coerce types
    df["Estimated Value ($)"] = (
        df["Estimated Value ($)"]
        .astype(str)
        .str.replace(r"[\$,\s]", "", regex=True)
        .pipe(pd.to_numeric, errors="coerce")
        .fillna(0)
        .astype(int)
    )
    df["Account / Name"] = df["Account / Name"].astype(str).str.strip().replace("nan", "")
    df["Notes"] = df["Notes"].fillna("").astype(str)

    # Normalise Type values
    def _fix_type(t: str) -> str:
        t = str(t).strip()
        for known in _ACCOUNT_TYPES:
            if known.lower() == t.lower():
                return known
        return "Other"

    df["Type"] = df["Type"].apply(_fix_type)

    # Drop blank-name rows
    df = df[df["Account / Name"].str.len() > 0].reset_index(drop=True)

    if df.empty:
        return pd.DataFrame(), ["CSV parsed but contained no valid rows."]

    return df[["Account / Name", "Type", "Estimated Value ($)", "Notes"]], warnings


def _recompute_recession_concern(config: dict, api_key: str) -> None:
    """Runs the AI computation and persists the result, then refreshes the page."""
    from signals.recession_concern import compute_recession_concern, save_concern_to_profile
    from data import market, macro as macro_mod
    from signals.recession import evaluate_recession_triggers

    fred_key = config.get("api_keys", {}).get("fred", "")
    with st.spinner("Fetching macro data and computing..."):
        try:
            unemployment_rate, _ = macro_mod.get_unemployment_rate(fred_key)
            uninverted = macro_mod.check_yield_curve_uninversion(fred_key)
            benchmark = config.get("tickers", {}).get("benchmark", "^GSPC")
            drawdown = market.get_drawdown_from_52w_high(benchmark)
        except Exception:
            unemployment_rate, uninverted, drawdown = 0.0, False, 0.0

        recession_status = evaluate_recession_triggers(
            unemployment_rate=unemployment_rate,
            yield_curve_uninverted=uninverted,
            drawdown_pct=drawdown,
            config=config,
        )
        concern = compute_recession_concern(recession_status, config, api_key)
        save_concern_to_profile(concern)

    st.success(f"Recession concern updated: **{concern['level'].upper()}** — {concern['reasoning']}")
    st.cache_data.clear()
    st.rerun()


# ── Main renderer ─────────────────────────────────────────────────────────────

def render_holdings_settings(config: dict, profile: dict) -> None:
    """
    Render the Financial Profile section of the Settings page.
    Replaces the old hardcoded 401k / MSFT / Robinhood inputs with a
    fully dynamic, editable holdings table plus risk & concentration controls.
    """
    st.caption("Manage your holdings, risk parameters, and concentration limits.")

    # ── Show pending recommendations at the top so they're never missed ───────
    _pending = profile.get("_pending_recommendations") or st.session_state.get("proposed_changes")
    if _pending:
        summary = _pending.get("summary", "")
        changes = _pending.get("changes", [])
        warnings = _pending.get("concentration_warnings", [])
        with st.container(border=True):
            st.markdown("#### Pending Recommendations")
            if summary and summary != "No changes detected in the financial profile.":
                st.info(summary)
            for w in warnings:
                st.warning(w)
            for c in changes:
                if c.get("changed"):
                    st.success(f"**{c['field']}**: {c['old_value']} → {c['new_value']}  \n_{c.get('reason', '')}_")
            if not warnings and not any(c.get("changed") for c in changes):
                st.caption("No configuration changes needed based on your current profile.")
            col_a, col_b = st.columns(2)
            with col_a:
                if st.button("✓ Apply Changes", type="primary", use_container_width=True, key="fp_apply_top"):
                    from signals import adaptive
                    new_config = adaptive.apply_proposed_changes(_pending, config)
                    backup_path = adaptive.backup_config(str(CONFIG_PATH))
                    adaptive.save_updated_config(new_config, str(CONFIG_PATH))
                    cleared = dict(profile)
                    cleared.pop("_pending_recommendations", None)
                    _save_profile(cleared)
                    st.cache_data.clear()
                    st.session_state.pop("proposed_changes", None)
                    st.session_state.pop("new_profile", None)
                    st.session_state["config_changed"] = True
                    st.rerun()
            with col_b:
                if st.button("✕ Dismiss", use_container_width=True, key="fp_dismiss_top"):
                    cleared = dict(profile)
                    cleared.pop("_pending_recommendations", None)
                    _save_profile(cleared)
                    st.session_state.pop("proposed_changes", None)
                    st.session_state.pop("new_profile", None)
                    st.rerun()
        st.divider()

    api_keys      = config.get("api_keys", {})
    ai_provider   = config.get("ai_provider", "anthropic")
    ai_key        = api_keys.get(ai_provider, "") or api_keys.get("anthropic", "")
    provider_label = "Claude" if ai_provider == "anthropic" else "GPT-4o"

    # Snapshot of what's on disk so we can detect changes later
    original_profile = dict(profile)

    # ── Part A — Holdings Table ────────────────────────────────────────────────
    st.markdown("#### Holdings")

    # ── CSV import expander ───────────────────────────────────────────────────
    with st.expander("Import from CSV", icon="📂"):
        up_col, dl_col = st.columns([2, 1])
        with up_col:
            uploaded = st.file_uploader(
                "Upload CSV",
                type=["csv"],
                label_visibility="collapsed",
                key="holdings_csv_upload",
            )

        with dl_col:
            st.download_button(
                "Download template",
                data=_TEMPLATE_DF.to_csv(index=False),
                file_name="holdings_template.csv",
                mime="text/csv",
                use_container_width=True,
            )
            st.caption("Columns: Account / Name, Type, Estimated Value ($), Notes")
            if uploaded:
                import_mode = st.radio(
                    "Import mode",
                    ["Replace all", "Append to existing"],
                    horizontal=True,
                    key="holdings_import_mode",
                )
                parsed_df, warnings = _parse_csv_import(uploaded)
                for w in warnings:
                    st.warning(w)
                if not parsed_df.empty:
                    st.dataframe(parsed_df, use_container_width=True, hide_index=True)
                    if st.button("Apply import", type="primary", key="holdings_apply_import"):
                        if import_mode == "Append to existing":
                            existing_df = _holdings_to_df(profile.get("existing_holdings", []))
                            combined = pd.concat([existing_df, parsed_df], ignore_index=True)
                            st.session_state["holdings_staged"] = combined
                        else:
                            st.session_state["holdings_staged"] = parsed_df
                        st.session_state.pop("holdings_data_editor", None)
                        st.session_state["holdings_just_imported"] = True
                        st.rerun()

    # Use staged import data if present — persists across renders until saved
    if "holdings_staged" in st.session_state:
        holdings_df = st.session_state["holdings_staged"]
    else:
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

    # Plan values are owned by the Plan Calculator — read from config
    new_weekly  = int(config.get("plan", {}).get("weekly_base_amount", 10000) or 10000)
    new_reserve = int(config.get("plan", {}).get("recession_reserve", 0) or 0)

    # ── Part C — Risk Parameters ───────────────────────────────────────────────
    st.markdown("#### Risk Parameters")

    cur_risk    = profile.get("risk_tolerance", "moderate-aggressive")
    cur_horizon = int(profile.get("investment_horizon_years", 10) or 10)
    cur_concern = profile.get("recession_concern_level", "medium")
    concern_reasoning = profile.get("recession_concern_reasoning", "")
    concern_computed_at = profile.get("recession_concern_computed_at", "")

    col_c1, col_c2 = st.columns(2)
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

    # Recession concern — AI-computed, read-only display
    txt_color, bg_color = _CONCERN_COLORS.get(cur_concern, ("#f59e0b", "rgba(245,158,11,0.12)"))
    computed_label = concern_computed_at[:10] if concern_computed_at else "never"
    st.markdown(
        f"""
        <div style="
            background: {bg_color};
            border: 1px solid {txt_color}44;
            border-radius: 10px;
            padding: 12px 16px;
            margin-top: 8px;
        ">
            <div style="font-size:10px; font-weight:800; letter-spacing:1px;
                        text-transform:uppercase; opacity:0.5; margin-bottom:6px;">
                Recession Concern — AI Computed
            </div>
            <div style="display:flex; align-items:center; gap:10px; flex-wrap:wrap;">
                <span style="
                    font-size:15px; font-weight:800; color:{txt_color};
                    text-transform:uppercase; letter-spacing:0.5px;
                ">{cur_concern}</span>
                <span style="font-size:12px; opacity:0.55;">Last computed: {computed_label}</span>
            </div>
            {"<div style='font-size:12px; opacity:0.65; margin-top:5px;'>" + concern_reasoning + "</div>" if concern_reasoning else ""}
        </div>
        """,
        unsafe_allow_html=True,
    )
    _rc_col, _ = st.columns([1, 2])
    with _rc_col:
        if st.button("Recompute", key="fp_recompute_concern", help="Re-run AI recession concern analysis"):
            _recompute_recession_concern(config, ai_key)

    new_concern = cur_concern  # read-only; value comes from profile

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

    st.caption("Sell signals fire when any holding exceeds these limits.")
    st.markdown("</div>", unsafe_allow_html=True)

    st.divider()

    # ── Part E — Free text + change detection + AI analysis ───────────────────
    free_text = st.text_area(
        "Context for AI Analysis",
        placeholder="e.g. 'Got a raise, expecting a large expense next quarter, shifting to more conservative'",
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

    if new_risk != cur_risk:
        changed_fields.append(("Risk tolerance", cur_risk, new_risk, "text"))

    if int(new_horizon) != cur_horizon:
        changed_fields.append(("Investment horizon", f"{cur_horizon} yrs", f"{int(new_horizon)} yrs", "text"))

    # recession_concern_level is AI-computed — not tracked as a user change

    if int(new_max_stock) != cur_max_stock:
        changed_fields.append(("Max single stock %", f"{cur_max_stock}%", f"{int(new_max_stock)}%", "text"))

    if int(new_max_sector) != cur_max_sector:
        changed_fields.append(("Max sector %", f"{cur_max_sector}%", f"{int(new_max_sector)}%", "text"))

    if int(new_max_tech) != cur_max_tech:
        changed_fields.append(("Max tech %", f"{cur_max_tech}%", f"{int(new_max_tech)}%", "text"))

    if free_text.strip():
        changed_fields.append(("Note", "", free_text.strip(), "text"))

    # ── Post-import prompt ────────────────────────────────────────────────────
    imported_pending = st.session_state.get("holdings_just_imported", False)
    if imported_pending:
        st.markdown(
            """
            <div style="
                background: rgba(99,102,241,0.10);
                border: 1px solid rgba(99,102,241,0.35);
                border-radius: 10px;
                padding: 14px 18px;
                margin: 12px 0;
            ">
                <div style="font-weight:700; margin-bottom:4px;">Holdings imported</div>
                <div style="font-size:13px; opacity:0.75;">
                    Review the table above, adjust any values, then click
                    <strong>Save &amp; Get Recommendations</strong> below.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    # ── Change summary ────────────────────────────────────────────────────────
    has_changes = bool(changed_fields) or imported_pending
    if changed_fields:
        with st.expander("Review changes", expanded=imported_pending):
            for name, old, new, kind in changed_fields:
                if kind == "dollar":
                    delta = new - old
                    sign  = "+" if delta >= 0 else ""
                    st.markdown(f"- **{name}**: {_fmt_dollar(old)} → {_fmt_dollar(new)} *({sign}{_fmt_dollar(delta)})*")
                else:
                    st.markdown(f"- **{name}**: {old} → {new}")
    elif not imported_pending:
        st.caption("No changes yet.")

    # ── Action buttons ────────────────────────────────────────────────────────
    st.markdown("<div style='margin-top:12px;'></div>", unsafe_allow_html=True)

    if ai_key:
        if st.button(
            f"Save & Get Recommendations from {provider_label}",
            type="primary",
            disabled=not has_changes,
            use_container_width=True,
            key="fp_analyze_btn",
        ):
            st.session_state.pop("holdings_just_imported", None)
            st.session_state.pop("holdings_staged", None)
            from signals import adaptive
            with st.spinner(f"Saving and analyzing with {provider_label}..."):
                proposed = adaptive.analyze_profile_changes(
                    old_profile=original_profile,
                    new_profile=new_profile,
                    current_config=config,
                    api_key=ai_key,
                )
            new_profile["_pending_recommendations"] = proposed
            _save_profile(new_profile)
            st.session_state["proposed_changes"] = proposed
            st.session_state["new_profile"]      = new_profile
            st.session_state["_profile_saved_msg"] = True
            st.rerun()
    else:
        if st.button(
            "Save Profile",
            type="primary",
            use_container_width=True,
            key="fp_save_btn",
            disabled=not has_changes,
        ):
            st.session_state.pop("holdings_just_imported", None)
            st.session_state.pop("holdings_staged", None)
            _save_profile(new_profile)
            st.success("Profile saved.")
            st.rerun()

    if st.session_state.pop("_profile_saved_msg", False):
        st.success("Profile saved.")


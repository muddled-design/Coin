"""
ai/analyzer.py — AI integration for news summarization and signal scoring.

Runs through the `claude` CLI in headless print mode (`claude -p`), which
authenticates via the Claude Pro/Max subscription login rather than a
per-token API key — no metered credits spent. Same mechanism as
infrastructure/jarvis/ask.sh and infrastructure/scripts/run-headless-task.sh
elsewhere in Atlantis. Every call here degrades to a deterministic,
non-AI fallback if the CLI is missing, times out, or the account is
logged out — the weekly report must never hard-fail because a model
call didn't work.
"""
from __future__ import annotations
import json
import logging
import os
import re
import shutil
import subprocess

logger = logging.getLogger(__name__)

_CLAUDE_BIN_CANDIDATES = [
    "~/.local/bin/claude",
    "/opt/homebrew/bin/claude",
    "/usr/local/bin/claude",
    "~/bin/claude",
]

_ERROR_PATTERN = re.compile(
    r"not logged in|please run /login|invalid api key|authentication|"
    r"unauthorized|rate limit|quota|usage limit|error:|command not found",
    re.IGNORECASE,
)

_JSON_FENCE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _resolve_claude_bin() -> str | None:
    """Resolve the claude binary explicitly rather than trusting PATH —
    a service launched by systemd/launchd often has a bare PATH that
    doesn't include wherever `claude` actually lives."""
    env_bin = os.environ.get("CLAUDE_BIN")
    if env_bin and os.path.isfile(env_bin) and os.access(env_bin, os.X_OK):
        return env_bin
    which = shutil.which("claude")
    if which:
        return which
    for cand in _CLAUDE_BIN_CANDIDATES:
        path = os.path.expanduser(cand)
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def _looks_like_error(text: str) -> bool:
    head = "\n".join(text.splitlines()[:3])
    return bool(_ERROR_PATTERN.search(head))


def _claude_cli(prompt: str, timeout: int = 45) -> str | None:
    """Runs `claude -p` with `prompt` on stdin, returns stdout or None."""
    claude_bin = _resolve_claude_bin()
    if not claude_bin:
        logger.warning("claude CLI not found — falling back to non-AI path")
        return None

    try:
        result = subprocess.run(
            [claude_bin, "-p", "--output-format", "text"],
            input=prompt,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.TimeoutExpired, OSError) as e:
        logger.error(f"claude -p failed to run: {e}")
        return None

    out = (result.stdout or "").strip()
    if not out or _looks_like_error(out):
        if out:
            logger.error(f"claude -p returned an error-shaped response: {out[:200]}")
        return None
    return out


def _extract_json_block(text: str) -> dict | None:
    """Pulls the first fenced ```json block out of text and parses it,
    falling back to parsing the whole response as JSON."""
    match = _JSON_FENCE.search(text)
    candidate = match.group(1) if match else text.strip()
    try:
        return json.loads(candidate)
    except (json.JSONDecodeError, TypeError):
        return None


def run_json_prompt(system: str, user_msg: str, schema: dict, timeout: int = 45) -> dict | None:
    """
    Generic claude-cli-backed structured call: sends system+user_msg, asks
    for a JSON object matching schema's required fields, returns the parsed
    dict or None if the CLI is unavailable/logged out/times out/the response
    doesn't validate. Shared primitive for one-off structured AI calls
    outside this module (signals/adaptive.py, signals/recession_concern.py)
    so they don't each duplicate the claude -p invocation + JSON-extraction
    plumbing that score_signals/get_ai_buy_allocations below use inline.
    """
    prompt = (
        f"{system}\n\n{user_msg}\n\n"
        "Respond with ONLY a fenced ```json code block containing a single JSON "
        f"object with exactly these fields: {json.dumps(schema['parameters']['properties'])}. "
        "No prose before or after the code block."
    )
    out = _claude_cli(prompt, timeout=timeout)
    if not out:
        return None
    parsed = _extract_json_block(out)
    if not parsed or not all(k in parsed for k in schema["parameters"]["required"]):
        logger.error("claude -p response failed schema validation in run_json_prompt")
        return None
    return parsed


def summarize_news(headlines: list[dict]) -> str:
    """
    Sends up to 20 headlines to Claude. Returns a 3-5 sentence plain
    English summary relevant to the portfolio. Falls back to a basic
    concatenation if the CLI is unavailable.
    """
    if not headlines:
        return "No recent headlines available."

    fallback = "AI summary unavailable. Top headlines: " + " | ".join(
        h.get("title", "") for h in headlines[:5]
    )

    headline_text = "\n".join(
        f"- [{h.get('source', '')}] {h.get('title', '')}: {h.get('summary', '')[:200]}"
        for h in headlines[:20]
    )
    system = (
        "You are a financial analyst summarizing market news for a personal investor. "
        "The portfolio focuses on: energy (XOM, CVX, XLE, EPD, SU), tech (NVDA, MSFT, AMZN, TSLA, QQQ), "
        "healthcare (VHT), consumer staples (XLP), international (EFA), bonds (BND), gold (GLD), "
        "and broad market (VOO). Summarize what matters to THIS portfolio in 3-5 sentences. "
        "Be direct and specific. Do not use bullet points."
    )
    prompt = f"{system}\n\nSummarize the following financial headlines:\n\n{headline_text}"

    out = _claude_cli(prompt)
    return out if out else fallback


def score_signals(
    weekly_drop: float,
    unemployment: float,
    yield_curve_spread: float,
    drawdown_from_high: float,
    news_summary: str,
    config: dict,
) -> dict:
    """
    Asks Claude to score the current market signals and return a
    structured recommendation. Falls back to rule-based scoring if the
    CLI is unavailable or the response doesn't parse.
    """
    schema = _weekly_signal_score_schema()
    prompt_body = get_weekly_action_prompt({
        "weekly_drop": weekly_drop,
        "unemployment": unemployment,
        "yield_curve_spread": yield_curve_spread,
        "drawdown_from_high": drawdown_from_high,
        "news_summary": news_summary,
        "config": config,
    })
    system = _get_scoring_system_prompt(config)
    prompt = (
        f"{system}\n\n{prompt_body}\n\n"
        "Respond with ONLY a fenced ```json code block containing a single JSON "
        f"object with exactly these fields: {json.dumps(schema['parameters']['properties'])}. "
        "No prose before or after the code block."
    )

    out = _claude_cli(prompt)
    if out:
        parsed = _extract_json_block(out)
        if parsed and all(k in parsed for k in schema["parameters"]["required"]):
            return parsed
        logger.error("claude -p response for score_signals failed schema validation")

    return _rule_based_score(weekly_drop, unemployment, yield_curve_spread,
                             drawdown_from_high, config)


def get_ai_buy_allocations(
    deploy_total: float,
    profile: dict,
    phase_target: dict,
    signals: dict,
    config: dict,
) -> dict | None:
    """
    Returns Claude-recommended per-ticker dollar allocations for this week's
    deployment, adjusted for current holdings and market signals.

    Returns:
        {
            "allocations": {ticker: {"dollar_amount": X, "pct": Y}},
            "summary": "one-line reasoning"
        }
    or None if unavailable (caller falls back to hardcoded phase allocations).
    """
    plan_tickers = config.get("tickers", {}).get("plan_positions", [])
    if not plan_tickers:
        return None

    schema = _buy_allocation_schema()
    prompt_body = _build_buy_allocation_prompt(deploy_total, profile, phase_target, signals, config)
    system = _get_buy_allocation_system_prompt()
    prompt = (
        f"{system}\n\n{prompt_body}\n\n"
        "Respond with ONLY a fenced ```json code block containing a single JSON "
        f"object with exactly these fields: {json.dumps(schema['parameters']['properties'])}. "
        "No prose before or after the code block."
    )

    out = _claude_cli(prompt)
    if not out:
        return None

    result = _extract_json_block(out)
    if not result or not all(k in result for k in schema["parameters"]["required"]):
        logger.error("claude -p response for get_ai_buy_allocations failed schema validation")
        return None

    raw_allocs = result.get("allocations", [])
    if not raw_allocs:
        return None

    # Normalize so amounts sum exactly to deploy_total
    total = sum(a.get("dollar_amount", 0) for a in raw_allocs)
    if total <= 0:
        return None
    scale = deploy_total / total

    allocations = {}
    for a in raw_allocs:
        ticker = a.get("ticker", "").upper()
        if ticker and a.get("dollar_amount", 0) > 0:
            amt = round(a["dollar_amount"] * scale, 2)
            allocations[ticker] = {
                "dollar_amount": amt,
                "pct": round(amt / deploy_total, 4),
            }

    return {
        "allocations": allocations,
        "summary": result.get("summary", ""),
    }


def _get_buy_allocation_system_prompt() -> str:
    return """You are a portfolio allocation engine for a personal investor running a disciplined DCA plan.
Your job is to recommend specific dollar amounts to deploy across plan tickers this week.

Rules:
- The dollar amounts you return MUST sum to the deploy_total provided.
- Only recommend tickers from the AVAILABLE TICKERS list.
- Start from the phase target allocations as your baseline.
- Reduce or zero out any ticker where the investor already holds an outsized position (above concentration limits).
- Reallocate freed-up capital to underweight tickers proportionally.
- When recession risk is elevated (HIGH/CRITICAL), skew toward defensive tickers (BND, GLD, VHT, XLP).
- When risk is LOW and it's a dip, lean into growth tickers (QQQ, VOO, NVDA) within phase limits.
- Be specific. Every dollar must be allocated."""


def _build_buy_allocation_prompt(
    deploy_total: float,
    profile: dict,
    phase_target: dict,
    signals: dict,
    config: dict,
) -> str:
    plan_tickers = config.get("tickers", {}).get("plan_positions", [])
    max_single_pct = profile.get("max_single_stock_pct", 15)
    max_sector_pct = profile.get("max_sector_pct", 35)
    max_tech_pct   = profile.get("max_tech_pct", 40)
    total_portfolio = profile.get("total_existing_portfolio", 0)

    # Anonymize financials before sending to AI:
    # - Individual positions rounded to nearest $5,000
    # - Total portfolio rounded to nearest $25,000
    # - Percentages rounded to nearest whole number
    # - Account names stripped — only tickers included
    def _round5k(v):   return int(round(v / 5000) * 5000)
    def _round25k(v):  return int(round(v / 25000) * 25000)

    anon_total = _round25k(total_portfolio) if total_portfolio else 0

    ticker_lines  = []
    cash_lines    = []
    account_lines = []
    for h in profile.get("existing_holdings", []):
        val  = h.get("estimated_value", 0) or 0
        tkr  = h.get("ticker", "")
        acct = h.get("account", "")
        anon_val = _round5k(val)
        anon_pct = round(val / total_portfolio * 100) if total_portfolio else 0
        if acct == "Cash" or tkr == "Cash":
            cash_lines.append(f"  Cash: ~${anon_val:,} (~{anon_pct}% of portfolio)")
        elif tkr or (acct and acct == acct.upper() and len(acct) <= 5 and acct.isalpha()):
            label = tkr or acct
            ticker_lines.append(f"  {label}: ~${anon_val:,} (~{anon_pct}% of portfolio)")
        else:
            # Opaque account — include approximate value but no name
            account_lines.append(f"  Untracked account: ~${anon_val:,} (~{anon_pct}% of portfolio, composition unknown)")

    holdings_parts = []
    if ticker_lines:
        holdings_parts.append("Per-ticker positions:\n" + "\n".join(ticker_lines))
    if cash_lines:
        holdings_parts.append("Cash (uninvested — consider when sizing buys):\n" + "\n".join(cash_lines))
    if account_lines:
        holdings_parts.append("Other accounts (composition unknown):\n" + "\n".join(account_lines))
    holdings_str = "\n".join(holdings_parts) or "  No holdings on file"

    # Phase targets
    target_lines = [
        f"  {t}: {pct*100:.0f}%  →  ${deploy_total * pct:,.0f}"
        for t, pct in phase_target.items() if pct > 0
    ]
    target_str = "\n".join(target_lines)

    news_summary   = signals.get("news_summary", "")
    risk_tolerance = signals.get("risk_tolerance", "moderate")

    news_block = f"\nNEWS CONTEXT:\n  {news_summary}" if news_summary else ""

    return f"""Determine this week's buy allocations.

DEPLOY TOTAL THIS WEEK: ${deploy_total:,.0f}

INVESTOR STRATEGY:
  Risk tolerance: {risk_tolerance}
  (conservative → stay defensive, moderate → follow phase, aggressive → lean growth/dips)

MARKET SIGNALS:
  Dip tier: {signals.get('dip_tier', 'Normal week')}
  Multiplier: {signals.get('multiplier', 1.0)}×
  AI risk level: {signals.get('risk_level', 'MEDIUM')}
  Recession triggers active: {signals.get('recession_triggers', 0)}/3
  S&P 500 weekly change: {signals.get('weekly_drop', 0):.2f}%
{news_block}

PHASE TARGET ALLOCATIONS (baseline before adjustments):
{target_str}

AVAILABLE TICKERS (only recommend these):
  {', '.join(plan_tickers)}

CURRENT HOLDINGS (total portfolio: ~${anon_total:,}):
{holdings_str}

CONCENTRATION LIMITS:
  Max single stock: {max_single_pct}%
  Max sector: {max_sector_pct}%
  Max tech: {max_tech_pct}%

Instructions:
1. Start from phase target allocations.
2. If any holding is already near or over its concentration limit, reduce that ticker's buy amount.
3. Redistribute freed capital to underweight tickers.
4. Factor in the investor's risk tolerance — aggressive investors can lean into growth tickers on dips; conservative investors should stay closer to defensive allocations regardless of dip size.
5. Use news context to adjust within-phase: if a sector has adverse headlines, shade away from it this week.
6. Return dollar amounts that sum to exactly ${deploy_total:,.0f}.
7. Write a one-sentence summary explaining the key adjustments made."""


def _buy_allocation_schema() -> dict:
    return {
        "description": "Recommend specific dollar amounts to deploy per ticker this week",
        "parameters": {
            "type": "object",
            "properties": {
                "allocations": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ticker":        {"type": "string"},
                            "dollar_amount": {"type": "number"},
                        },
                        "required": ["ticker", "dollar_amount"],
                    },
                },
                "summary": {"type": "string"},
            },
            "required": ["allocations", "summary"],
        },
    }


def get_weekly_action_prompt(context: dict) -> str:
    weekly_drop        = context.get("weekly_drop", 0)
    unemployment       = context.get("unemployment", 0)
    yield_curve_spread = context.get("yield_curve_spread", 0)
    drawdown_from_high = context.get("drawdown_from_high", 0)
    news_summary        = context.get("news_summary", "No news available.")
    config              = context.get("config", {})

    current_week = config.get("plan", {}).get("current_week", 1)
    base_amount  = config.get("plan", {}).get("weekly_base_amount", 10000)

    return f"""Current market signals for weekly investment decision:

MARKET DATA:
- S&P 500 weekly change: {weekly_drop:.2f}%
- S&P 500 drawdown from 52-week high: {drawdown_from_high:.2f}%

MACRO DATA:
- Unemployment rate: {unemployment:.1f}%
- Yield curve spread (10yr - 2yr): {yield_curve_spread:.2f}%

NEWS SUMMARY:
{news_summary}

PLAN STATUS:
- Current week: {current_week} of {config.get('plan', {}).get('total_weeks', 36)}
- Base weekly deploy: ${base_amount:,}

Please use the weekly_signal_score tool to provide your assessment."""


# ── Shared schemas & prompts ──────────────────────────────────────────────────

def _weekly_signal_score_schema() -> dict:
    return {
        "description": "Score the current market signals and provide action recommendation",
        "parameters": {
            "type": "object",
            "properties": {
                "dip_tier":                  {"type": "string"},
                "multiplier":                {"type": "number"},
                "deploy_amount":             {"type": "number"},
                "recession_triggers_firing": {"type": "integer"},
                "reserve_action":            {"type": "string"},
                "risk_level": {
                    "type": "string",
                    "enum": ["LOW", "MEDIUM", "HIGH", "CRITICAL"],
                },
                "action":    {"type": "string"},
                "reasoning": {"type": "string"},
            },
            "required": [
                "dip_tier", "multiplier", "deploy_amount",
                "recession_triggers_firing", "reserve_action",
                "risk_level", "action", "reasoning",
            ],
        },
    }


def _get_scoring_system_prompt(config: dict) -> str:
    dip_tiers = config.get("dip_tiers", [])
    tiers_desc = "\n".join(
        f"  - {t['label']}: S&P drop {t['min_drop']}%–{t['max_drop']}% → {t['multiplier']}× base"
        for t in dip_tiers
    )
    unemp_threshold = config.get("recession_triggers", {}).get("unemployment", {}).get("threshold", 4.8)
    dd_threshold    = config.get("recession_triggers", {}).get("market_drawdown", {}).get("threshold_pct", -20.0)

    return f"""You are an investment signal monitor for a personal investor following a disciplined DCA plan.

PLAN RULES:
Dip tiers (based on S&P 500 weekly % drop):
{tiers_desc}

Recession triggers (3 total):
1. Unemployment rate > {unemp_threshold}%
2. Yield curve uninversion (crossed positive after being negative 60+ days)
3. S&P 500 drawdown from 52-week high > {abs(dd_threshold)}%

Reserve actions:
- 0–1 triggers firing: HOLD reserve
- 2 triggers: DEPLOY_HALF ($15,000 into BND + GLD)
- 3 triggers: DEPLOY_FULL ($30,000 into VHT, BND, VOO)

Your job: evaluate the signals, determine the correct tier and risk level, and give a clear 1-sentence action.
Be precise, not vague. The user will act on this recommendation."""


def _rule_based_score(
    weekly_drop: float,
    unemployment: float,
    yield_curve_spread: float,
    drawdown_from_high: float,
    config: dict,
) -> dict:
    """Fallback rule-based scoring when the AI CLI is unavailable."""
    from signals.dip_trigger import calculate_dip_tier
    from signals.recession import evaluate_recession_triggers

    tier = calculate_dip_tier(weekly_drop, config)
    recession = evaluate_recession_triggers(
        unemployment_rate=unemployment,
        yield_curve_uninverted=False,
        drawdown_pct=drawdown_from_high,
        config=config,
    )

    triggers = recession["triggers_firing"]
    if triggers == 0:
        risk_level = "LOW" if abs(weekly_drop) < 2 else "MEDIUM"
    elif triggers == 1:
        risk_level = "MEDIUM"
    elif triggers == 2:
        risk_level = "HIGH"
    else:
        risk_level = "CRITICAL"

    return {
        "dip_tier":                  tier["label"],
        "multiplier":                tier["multiplier"],
        "deploy_amount":             tier["deploy_amount"],
        "recession_triggers_firing": triggers,
        "reserve_action":            recession["reserve_action"],
        "risk_level":                risk_level,
        "action":    f"Deploy ${tier['deploy_amount']:,} this week ({tier['multiplier']}× — {tier['label']}). {recession['reserve_message']}",
        "reasoning": "Rule-based scoring (AI unavailable). Based on current dip tier and recession trigger count.",
    }

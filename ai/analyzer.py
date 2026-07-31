"""
ai/analyzer.py — AI integration for news summarization and signal scoring.
Supports Anthropic (Claude) and OpenAI (GPT-4o) as interchangeable providers.
"""
from __future__ import annotations
import json
import logging

logger = logging.getLogger(__name__)

# Model mapping per provider
_MODELS = {
    "anthropic": {"fast": "claude-haiku-4-5-20251001", "smart": "claude-sonnet-4-6"},
    "openai":    {"fast": "gpt-4o-mini",                "smart": "gpt-4o"},
}

_PLACEHOLDER_KEYS = {"YOUR_ANTHROPIC_KEY", "YOUR_OPENAI_KEY", ""}


def summarize_news(headlines: list[dict], api_key: str,
                   provider: str = "anthropic") -> str:
    """
    Sends up to 20 headlines to the AI provider.
    Returns a 3-5 sentence plain English summary relevant to the portfolio.
    Falls back to a basic concatenation if the API is unavailable.
    """
    if not headlines:
        return "No recent headlines available."

    if not api_key or api_key in _PLACEHOLDER_KEYS:
        titles = [h.get("title", "") for h in headlines[:5]]
        return "AI summary unavailable. Recent headlines: " + " | ".join(titles)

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
    user_msg = f"Summarize the following financial headlines:\n\n{headline_text}"

    try:
        if provider == "openai":
            return _openai_chat(api_key, system, user_msg, model="fast", max_tokens=400)
        else:
            return _anthropic_chat(api_key, system, user_msg, model="fast", max_tokens=400)
    except Exception as e:
        logger.error(f"AI error in summarize_news ({provider}): {e}")
        titles = [h.get("title", "") for h in headlines[:5]]
        return "AI summary unavailable. Top headlines: " + " | ".join(titles)


def score_signals(
    weekly_drop: float,
    unemployment: float,
    yield_curve_spread: float,
    drawdown_from_high: float,
    news_summary: str,
    api_key: str,
    config: dict,
    provider: str = "anthropic",
) -> dict:
    """
    Sends all current signal values to the AI provider and asks it to score risk.
    Returns structured dict. Falls back to rule-based scoring if API unavailable.
    """
    if not api_key or api_key in _PLACEHOLDER_KEYS:
        return _rule_based_score(weekly_drop, unemployment, yield_curve_spread,
                                 drawdown_from_high, config)

    prompt = get_weekly_action_prompt({
        "weekly_drop": weekly_drop,
        "unemployment": unemployment,
        "yield_curve_spread": yield_curve_spread,
        "drawdown_from_high": drawdown_from_high,
        "news_summary": news_summary,
        "config": config,
    })
    system = _get_scoring_system_prompt(config)
    tool_schema = _weekly_signal_score_schema()

    try:
        if provider == "openai":
            return _openai_tool_call(api_key, system, prompt,
                                     tool_name="weekly_signal_score",
                                     tool_schema=tool_schema,
                                     model="smart", max_tokens=1000)
        else:
            return _anthropic_tool_call(api_key, system, prompt,
                                        tool_name="weekly_signal_score",
                                        tool_schema=tool_schema,
                                        model="smart", max_tokens=1000)
    except Exception as e:
        logger.error(f"AI error in score_signals ({provider}): {e}")

    return _rule_based_score(weekly_drop, unemployment, yield_curve_spread,
                             drawdown_from_high, config)


def get_ai_buy_allocations(
    deploy_total: float,
    profile: dict,
    phase_target: dict,
    signals: dict,
    api_key: str,
    config: dict,
    provider: str = "anthropic",
) -> dict:
    """
    Returns AI-recommended per-ticker dollar allocations for this week's deployment,
    adjusted for current holdings and market signals.

    Returns:
        {
            "allocations": {ticker: {"dollar_amount": X, "pct": Y}},
            "summary": "one-line reasoning"
        }
    or None if AI unavailable (caller falls back to hardcoded phase allocations).
    """
    if not api_key or api_key in _PLACEHOLDER_KEYS:
        return None

    plan_tickers = config.get("tickers", {}).get("plan_positions", [])
    if not plan_tickers:
        return None

    prompt = _build_buy_allocation_prompt(deploy_total, profile, phase_target, signals, config)
    system = _get_buy_allocation_system_prompt()
    tool_schema = _buy_allocation_schema()

    try:
        if provider == "openai":
            result = _openai_tool_call(api_key, system, prompt,
                                       tool_name="weekly_buy_allocations",
                                       tool_schema=tool_schema,
                                       model="smart", max_tokens=1500)
        else:
            result = _anthropic_tool_call(api_key, system, prompt,
                                          tool_name="weekly_buy_allocations",
                                          tool_schema=tool_schema,
                                          model="smart", max_tokens=1500)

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

    except Exception as e:
        logger.error(f"AI error in get_ai_buy_allocations ({provider}): {e}")
        return None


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
    news_summary       = context.get("news_summary", "No news available.")
    config             = context.get("config", {})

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


# ── Private: Anthropic ────────────────────────────────────────────────────────

def _anthropic_chat(api_key: str, system: str, user_msg: str,
                    model: str = "fast", max_tokens: int = 400) -> str:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.create(
        model=_MODELS["anthropic"][model],
        max_tokens=max_tokens,
        temperature=0,
        system=system,
        messages=[{"role": "user", "content": user_msg}],
    )
    return response.content[0].text.strip()


def _anthropic_tool_call(api_key: str, system: str, user_msg: str,
                         tool_name: str, tool_schema: dict,
                         model: str = "smart", max_tokens: int = 1000) -> dict:
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.create(
        model=_MODELS["anthropic"][model],
        max_tokens=max_tokens,
        temperature=0,
        system=system,
        messages=[{"role": "user", "content": user_msg}],
        tools=[{
            "name": tool_name,
            "description": tool_schema.get("description", ""),
            "input_schema": tool_schema["parameters"],
        }],
        tool_choice={"type": "tool", "name": tool_name},
    )
    for block in response.content:
        if block.type == "tool_use" and block.name == tool_name:
            return block.input
    raise ValueError(f"Anthropic returned no tool_use block for {tool_name}")


# ── Private: OpenAI ───────────────────────────────────────────────────────────

def _openai_chat(api_key: str, system: str, user_msg: str,
                 model: str = "fast", max_tokens: int = 400) -> str:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=_MODELS["openai"][model],
        max_tokens=max_tokens,
        temperature=0,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user_msg},
        ],
    )
    return response.choices[0].message.content.strip()


def _openai_tool_call(api_key: str, system: str, user_msg: str,
                      tool_name: str, tool_schema: dict,
                      model: str = "smart", max_tokens: int = 1000) -> dict:
    from openai import OpenAI
    client = OpenAI(api_key=api_key)
    response = client.chat.completions.create(
        model=_MODELS["openai"][model],
        max_tokens=max_tokens,
        temperature=0,
        messages=[
            {"role": "system", "content": system},
            {"role": "user",   "content": user_msg},
        ],
        tools=[{
            "type": "function",
            "function": {
                "name": tool_name,
                "description": tool_schema.get("description", ""),
                "parameters": tool_schema["parameters"],
            },
        }],
        tool_choice={"type": "function", "function": {"name": tool_name}},
    )
    tool_calls = response.choices[0].message.tool_calls
    if tool_calls:
        return json.loads(tool_calls[0].function.arguments)
    raise ValueError(f"OpenAI returned no tool call for {tool_name}")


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
    """Fallback rule-based scoring when AI API is unavailable."""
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

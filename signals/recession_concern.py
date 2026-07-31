"""
signals/recession_concern.py — AI-computed recession concern level.

Uses the current macro trigger data (unemployment, yield curve, drawdown) to ask
the configured AI provider to assess overall recession concern as "low", "medium",
or "high". The result is written to profile.yaml and used throughout the app.
"""
import logging
import yaml
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)

PROFILE_PATH = Path(__file__).parent.parent / "profile.yaml"

_CONCERN_LEVELS = ["low", "medium", "high"]

_SYSTEM_PROMPT = """You are a macroeconomic risk analyst. Based on current US macro indicators,
you assess whether recession concern is low, medium, or high for a long-term individual investor.

Rules:
- "low": macro data is healthy, no triggers firing, no immediate concern
- "medium": 1 trigger is active OR indicators are deteriorating but not alarming
- "high": 2+ triggers are firing OR a single trigger is severely breached

Be conservative — only rate "high" when data clearly warrants it."""


def compute_recession_concern(recession_status: dict, config: dict, api_key: str) -> dict:
    """
    Calls the AI to assess recession concern from the evaluated trigger data.

    Args:
        recession_status: output of signals.recession.evaluate_recession_triggers()
        config: full app config (used to pick provider and keys)
        api_key: fallback API key

    Returns:
        {"level": "low"|"medium"|"high", "reasoning": str, "computed_at": ISO timestamp}
    """
    from ai.analyzer import _anthropic_tool_call, _openai_tool_call

    provider = config.get("ai_provider", "anthropic")
    api_keys = config.get("api_keys", {})
    if provider == "openai":
        api_key = api_keys.get("openai", "") or api_key
    else:
        api_key = api_keys.get("anthropic", "") or api_key

    triggers_firing = recession_status.get("triggers_firing", 0)
    detail = recession_status.get("trigger_detail", {})
    unemp = detail.get("unemployment", {})
    yc = detail.get("yield_curve", {})
    dd = detail.get("drawdown", {})

    prompt = f"""Current US macro conditions as of today:

RECESSION TRIGGERS ({triggers_firing}/3 firing):
1. Unemployment: {"FIRING" if unemp.get("firing") else "clear"} — rate {unemp.get("value", "N/A")}% vs threshold {unemp.get("threshold", "N/A")}%
2. Yield curve uninversion: {"FIRING" if yc.get("firing") else "clear"} — uninverted={yc.get("uninverted", False)}
3. Market drawdown: {"FIRING" if dd.get("firing") else "clear"} — S&P 500 {dd.get("value", "N/A"):.1f}% from 52-week high (threshold: {dd.get("threshold", "N/A")}%)

Reserve action recommended: {recession_status.get("reserve_action", "HOLD")}
Overall alert level: {recession_status.get("alert_level", "GREEN")}

Based on this data, assess the recession concern level for a long-term individual investor."""

    tool_schema = {
        "description": "Assess recession concern level from current macro conditions",
        "parameters": {
            "type": "object",
            "properties": {
                "level": {
                    "type": "string",
                    "enum": ["low", "medium", "high"],
                    "description": "Overall recession concern level",
                },
                "reasoning": {
                    "type": "string",
                    "description": "One or two sentences explaining why this level was chosen",
                },
            },
            "required": ["level", "reasoning"],
        },
    }

    try:
        if provider == "openai":
            result = _openai_tool_call(
                api_key, _SYSTEM_PROMPT, prompt,
                tool_name="assess_recession_concern",
                tool_schema=tool_schema,
                model="fast",
                max_tokens=200,
            )
        else:
            result = _anthropic_tool_call(
                api_key, _SYSTEM_PROMPT, prompt,
                tool_name="assess_recession_concern",
                tool_schema=tool_schema,
                model="fast",
                max_tokens=200,
            )

        level = result.get("level", "medium")
        if level not in _CONCERN_LEVELS:
            level = "medium"

        return {
            "level": level,
            "reasoning": result.get("reasoning", ""),
            "computed_at": datetime.now().isoformat(),
        }

    except Exception as e:
        logger.error(f"AI error in compute_recession_concern ({provider}): {e}")

    # Fallback: derive from triggers count without AI
    fallback = {0: "low", 1: "medium", 2: "high", 3: "high"}.get(triggers_firing, "medium")
    return {
        "level": fallback,
        "reasoning": f"Fallback: {triggers_firing}/3 recession triggers firing.",
        "computed_at": datetime.now().isoformat(),
    }


def save_concern_to_profile(concern: dict, profile_path: Path = PROFILE_PATH) -> None:
    """Writes the computed concern level and metadata into profile.yaml."""
    if not profile_path.exists():
        return
    try:
        with open(profile_path) as f:
            profile = yaml.safe_load(f) or {}
        profile["recession_concern_level"] = concern["level"]
        profile["recession_concern_reasoning"] = concern.get("reasoning", "")
        profile["recession_concern_computed_at"] = concern.get("computed_at", "")
        with open(profile_path, "w") as f:
            yaml.dump(profile, f, default_flow_style=False, allow_unicode=True)
        logger.info(f"Recession concern saved: {concern['level']}")
    except Exception as e:
        logger.error(f"Failed to save recession concern to profile: {e}")

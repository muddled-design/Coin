"""
signals/adaptive.py — Adaptive plan engine.
Analyzes profile changes and proposes config adjustments via Claude.
"""
import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Optional

import yaml

logger = logging.getLogger(__name__)


def analyze_profile_changes(
    old_profile: dict,
    new_profile: dict,
    current_config: dict,
    api_key: str,
) -> dict:
    """
    Compares old and new profile. Sends changes to the AI provider for config
    adjustment recommendations. Supports "anthropic" and "openai".
    Provider is read from current_config["ai_provider"] (defaults to "anthropic").

    Returns a proposed_changes dict with summary, per-field changes, allocation changes,
    and concentration warnings.
    """
    from ai.analyzer import _anthropic_tool_call, _openai_tool_call

    provider = current_config.get("ai_provider", "anthropic")
    api_keys = current_config.get("api_keys", {})
    if provider == "openai":
        api_key = api_keys.get("openai", "") or api_key
    else:
        api_key = api_keys.get("anthropic", "") or api_key

    changes_summary = _summarize_profile_diff(old_profile, new_profile)
    prompt  = _build_recalibration_prompt(old_profile, new_profile, current_config, changes_summary)
    system  = _get_recalibration_system_prompt()
    tool_schema = {
        "description": "Propose specific config changes based on the updated financial profile",
        "parameters": {
            "type": "object",
            "properties": {
                "summary": {"type": "string"},
                "changes": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "field":     {"type": "string"},
                            "old_value": {},
                            "new_value": {},
                            "changed":   {"type": "boolean"},
                            "reason":    {"type": "string"},
                        },
                        "required": ["field", "old_value", "new_value", "changed", "reason"],
                    },
                },
                "allocation_changes":     {"type": "object"},
                "concentration_warnings": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["summary", "changes", "allocation_changes", "concentration_warnings"],
        },
    }

    try:
        if provider == "openai":
            return _openai_tool_call(api_key, system, prompt,
                                     tool_name="propose_plan_changes",
                                     tool_schema=tool_schema,
                                     model="smart", max_tokens=2000)
        else:
            return _anthropic_tool_call(api_key, system, prompt,
                                        tool_name="propose_plan_changes",
                                        tool_schema=tool_schema,
                                        model="smart", max_tokens=2000)
    except Exception as e:
        logger.error(f"AI error in analyze_profile_changes ({provider}): {e}")

    return {
        "summary": "Unable to analyze changes — AI API unavailable.",
        "changes": [],
        "allocation_changes": {},
        "concentration_warnings": [],
    }


def apply_proposed_changes(proposed: dict, config: dict) -> dict:
    """
    Applies the proposed changes to the config dict.
    Returns the updated config (does not save to disk).
    """
    import copy
    new_config = copy.deepcopy(config)

    for change in proposed.get("changes", []):
        if not change.get("changed"):
            continue
        field_path = change["field"].split(".")
        new_value = change["new_value"]
        _set_nested(new_config, field_path, new_value)

    # Apply allocation changes if present
    alloc_changes = proposed.get("allocation_changes", {})
    if alloc_changes:
        # These would update PHASE_ALLOCATIONS — store in config for reference
        new_config.setdefault("proposed_allocations", {}).update(alloc_changes)

    # Recalculate weekly_base_amount whenever plan financials change
    plan = new_config.get("plan", {})
    total_capital     = plan.get("total_capital", 0) or 0
    recession_reserve = plan.get("recession_reserve", 0) or 0
    total_weeks       = plan.get("total_weeks", 36) or 36
    if total_capital > 0:
        deployable = max(0, total_capital - recession_reserve)
        plan["weekly_base_amount"] = int(deployable / max(1, total_weeks))

    return new_config


def backup_config(config_path: str) -> str:
    """
    Saves a timestamped backup of the current config before overwriting.
    Returns the backup file path.
    """
    timestamp = datetime.now().strftime("%Y-%m-%dT%H-%M")
    backup_dir = Path(config_path).parent / "config_backups"
    backup_dir.mkdir(exist_ok=True)
    backup_path = backup_dir / f"config_{timestamp}.yaml"
    shutil.copy2(config_path, backup_path)
    logger.info(f"Config backed up to {backup_path}")
    return str(backup_path)


def save_updated_config(new_config: dict, config_path: str) -> None:
    """Writes the updated config to disk after user confirmation."""
    with open(config_path, "w") as f:
        yaml.dump(new_config, f, default_flow_style=False, allow_unicode=True)
    logger.info(f"Config updated at {config_path}")


# ── Helpers ──────────────────────────────────────────────────────────────────

def _summarize_profile_diff(old: dict, new: dict) -> str:
    lines = []

    # Top-level scalar fields (portfolio total compared as a whole, not per holding)
    scalar_fields = [
        ("total_existing_portfolio",  "Total portfolio"),
        ("risk_tolerance",            "Risk tolerance"),
        ("recession_concern_level",   "Recession concern"),
        ("investment_horizon_years",  "Investment horizon (years)"),
        ("total_capital_to_deploy",   "Capital to deploy"),
        ("recession_reserve_amount",  "Recession reserve"),
    ]
    for key, label in scalar_fields:
        old_val = old.get(key)
        new_val = new.get(key)
        if old_val != new_val:
            lines.append(f"{label}: {old_val} → {new_val}")

    # Concentration limits — surface changes explicitly
    concentration_fields = [
        ("max_single_stock_pct", "Max single stock %"),
        ("max_sector_pct",       "Max sector %"),
        ("max_tech_pct",         "Max tech %"),
    ]
    for key, label in concentration_fields:
        old_val = old.get(key)
        new_val = new.get(key)
        if old_val != new_val and (old_val is not None or new_val is not None):
            lines.append(f"{label}: {old_val} → {new_val}")

    # Holdings: report additions / removals / net value shift (not per-field drilling)
    old_keys = {h.get("account") or h.get("ticker") for h in old.get("existing_holdings", [])}
    new_keys = {h.get("account") or h.get("ticker") for h in new.get("existing_holdings", [])}
    added   = new_keys - old_keys
    removed = old_keys - new_keys
    if added:
        lines.append(f"Holdings added: {', '.join(sorted(k for k in added if k))}")
    if removed:
        lines.append(f"Holdings removed: {', '.join(sorted(k for k in removed if k))}")

    return "\n".join(lines) if lines else "No changes detected."


def _set_nested(d: dict, keys: list, value):
    """Set a nested dict value given a list of keys."""
    for k in keys[:-1]:
        d = d.setdefault(k, {})
    d[keys[-1]] = value


def _get_recalibration_system_prompt() -> str:
    return """You are a financial planning assistant helping recalibrate a personal investment plan.
The user follows a disciplined dollar-cost averaging strategy with:
- Weekly deployments across diversified ETFs and individual stocks
- A recession reserve held in SGOV for crash deployment
- Phase-based allocations that shift from defensive to opportunistic over 36 weeks
- Strict concentration limits to avoid over-exposure to any single stock or sector

When analyzing profile changes, you must:
1. Identify which specific config values should change and by exactly how much
2. Explain each change in plain English the user can understand
3. Flag concentration warnings clearly
4. Note if the overall plan structure should change
5. Confirm what stays the same and why
6. Be conservative — do not recommend dramatic changes without strong justification"""


def _build_recalibration_prompt(old_profile: dict, new_profile: dict, config: dict, diff: str) -> str:
    # Extract concentration limits from new profile for explicit callout
    conc = {
        "max_single_stock_pct": new_profile.get("max_single_stock_pct", 15),
        "max_sector_pct":       new_profile.get("max_sector_pct", 35),
        "max_tech_pct":         new_profile.get("max_tech_pct", 40),
    }
    conc_block = (
        f"  max_single_stock_pct: {conc['max_single_stock_pct']}%\n"
        f"  max_sector_pct:       {conc['max_sector_pct']}%\n"
        f"  max_tech_pct:         {conc['max_tech_pct']}%"
    )

    return f"""The user has updated their financial profile. Please analyze the changes and recommend specific config adjustments.

WHAT CHANGED:
{diff}

ACTIVE CONCENTRATION LIMITS (sell signals fire when exceeded):
{conc_block}

OLD PROFILE:
{json.dumps(old_profile, indent=2)}

NEW PROFILE:
{json.dumps(new_profile, indent=2)}

CURRENT PLAN CONFIG:
{json.dumps(config, indent=2)}

Please use the propose_plan_changes tool to return your recommendations.
When evaluating concentration: flag any existing or proposed holdings that would breach the limits above."""

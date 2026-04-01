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
    provider: str = "anthropic",
) -> dict:
    """
    Compares old and new profile. Sends changes to the AI provider for config
    adjustment recommendations. Supports "anthropic" and "openai".

    Returns a proposed_changes dict with summary, per-field changes, allocation changes,
    and concentration warnings.
    """
    from ai.analyzer import _anthropic_tool_call, _openai_tool_call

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

    # Top-level scalar fields
    fields = [
        ("total_existing_portfolio", "Total portfolio"),
        ("risk_tolerance", "Risk tolerance"),
        ("recession_concern_level", "Recession concern"),
        ("total_capital_to_deploy", "Capital to deploy"),
        ("recession_reserve_amount", "Recession reserve"),
    ]
    for key, label in fields:
        old_val = old.get(key)
        new_val = new.get(key)
        if old_val != new_val:
            lines.append(f"{label}: {old_val} → {new_val}")

    # Per-holding value changes
    old_holdings = {h.get("account") or h.get("ticker"): h for h in old.get("existing_holdings", [])}
    new_holdings = {h.get("account") or h.get("ticker"): h for h in new.get("existing_holdings", [])}
    for key, new_h in new_holdings.items():
        old_h = old_holdings.get(key, {})
        for val_key in ("estimated_value", "total_estimated_value"):
            old_v = old_h.get(val_key)
            new_v = new_h.get(val_key)
            if old_v != new_v and (old_v is not None or new_v is not None):
                lines.append(f"{key} {val_key}: {old_v} → {new_v}")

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
    return f"""The user has updated their financial profile. Please analyze the changes and recommend specific config adjustments.

WHAT CHANGED:
{diff}

OLD PROFILE:
{json.dumps(old_profile, indent=2)}

NEW PROFILE:
{json.dumps(new_profile, indent=2)}

CURRENT PLAN CONFIG:
{json.dumps(config, indent=2)}

Please use the propose_plan_changes tool to return your recommendations."""

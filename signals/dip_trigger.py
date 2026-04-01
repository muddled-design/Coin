"""
signals/dip_trigger.py — Weekly dip tier calculator.
Maps S&P 500 weekly % change to a deployment multiplier.
"""

PHASE_ALLOCATIONS = {
    "Phase 1 — Defensive Core": {
        "VHT": 0.20, "XLP": 0.18, "BND": 0.18, "GLD": 0.14,
        "EFA": 0.00, "VOO": 0.10, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.00, "CVX": 0.04, "NVDA": 0.02
    },
    "Phase 2 — Balanced Growth": {
        "VHT": 0.15, "XLP": 0.12, "BND": 0.12, "GLD": 0.10,
        "EFA": 0.15, "VOO": 0.12, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.05, "CVX": 0.03, "NVDA": 0.02
    },
    "Phase 3 — Opportunistic": {
        "VHT": 0.12, "XLP": 0.10, "BND": 0.10, "GLD": 0.10,
        "EFA": 0.15, "VOO": 0.12, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.08, "CVX": 0.03, "NVDA": 0.06
    },
    "Phase 4 — 2027 Bridge": {
        "VHT": 0.10, "XLP": 0.10, "BND": 0.15, "GLD": 0.12,
        "EFA": 0.15, "VOO": 0.12, "XLE": 0.08, "XOM": 0.06,
        "QQQ": 0.08, "CVX": 0.03, "NVDA": 0.01
    },
}


def get_current_phase(current_week: int, config: dict) -> str:
    """Returns the phase name for the given week number."""
    for phase in config.get("plan", {}).get("phases", []):
        start, end = phase["weeks"]
        if start <= current_week <= end:
            return phase["name"]
    return "Phase 1 — Defensive Core"


def get_current_week_base(config: dict) -> int:
    """
    Returns the base weekly investment amount for the current plan week.
    Phase 1–3: $10,000. Phase 4: $5,000.
    """
    current_week = config.get("plan", {}).get("current_week", 1)
    for phase in config.get("plan", {}).get("phases", []):
        start, end = phase["weeks"]
        if start <= current_week <= end:
            return phase.get("base", config["plan"]["weekly_base_amount"])
    return config.get("plan", {}).get("weekly_base_amount", 10000)


def calculate_dip_tier(weekly_drop_pct: float, config: dict) -> dict:
    """
    Given a weekly S&P 500 % change (pass the raw value, e.g. -3.2 for a drop),
    returns the matching tier and deploy amount.

    Returns:
    {
        "label": "Minor dip",
        "multiplier": 1.5,
        "weekly_drop_pct": 3.2,
        "base_amount": 10000,
        "deploy_amount": 15000,
        "phase": "Phase 2 — Balanced Growth"
    }
    """
    # Normalize: work with magnitude of drop (positive number)
    drop_magnitude = abs(min(weekly_drop_pct, 0))  # Only drops matter; gains → 0

    current_week = config.get("plan", {}).get("current_week", 1)
    phase = get_current_phase(current_week, config)
    base_amount = get_current_week_base(config)

    tiers = config.get("dip_tiers", [])
    matched_tier = tiers[0] if tiers else {"label": "Normal week", "multiplier": 1.0}

    for tier in tiers:
        if tier["min_drop"] <= drop_magnitude <= tier["max_drop"]:
            matched_tier = tier
            break

    deploy_amount = int(base_amount * matched_tier["multiplier"])

    return {
        "label": matched_tier["label"],
        "multiplier": matched_tier["multiplier"],
        "weekly_drop_pct": weekly_drop_pct,
        "base_amount": base_amount,
        "deploy_amount": deploy_amount,
        "phase": phase,
    }


def get_phase_allocations(current_week: int, config: dict) -> dict:
    """
    Returns {ticker: pct} allocation dict for the current phase.
    """
    phase = get_current_phase(current_week, config)
    return PHASE_ALLOCATIONS.get(phase, PHASE_ALLOCATIONS["Phase 1 — Defensive Core"])

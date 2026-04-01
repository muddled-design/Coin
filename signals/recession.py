"""
signals/recession.py — Evaluates the three recession triggers and reserve logic.
"""

RESERVE_ACTIONS = {
    0: "HOLD",         # 0 triggers: reserve earns yield, no action
    1: "HOLD",         # 1 trigger: watch closely, still hold
    2: "DEPLOY_HALF",  # 2 triggers: deploy $15K into BND + GLD
    3: "DEPLOY_FULL",  # 3 triggers: deploy full $30K into VHT, BND, VOO
}

ALERT_LEVELS = {
    0: "GREEN",
    1: "AMBER",
    2: "RED",
    3: "RED",
}

RESERVE_MESSAGES = {
    "HOLD": "Reserve holding in SGOV. Monitor signals.",
    "DEPLOY_HALF": "2 of 3 triggers firing. Deploy $15,000 from reserve into BND and GLD.",
    "DEPLOY_FULL": "All 3 triggers firing. Deploy full $30,000 reserve into VHT, BND, and VOO.",
}


def evaluate_recession_triggers(
    unemployment_rate: float,
    yield_curve_uninverted: bool,
    drawdown_pct: float,
    config: dict,
) -> dict:
    """
    Evaluates each of the 3 triggers and returns status.

    Returns:
    {
        "triggers_firing": 2,
        "trigger_detail": {
            "unemployment": {"firing": True, "value": 5.1, "threshold": 4.8},
            "yield_curve":  {"firing": True,  "uninverted": True},
            "drawdown":     {"firing": False, "value": -14.2, "threshold": -20.0}
        },
        "reserve_action": "DEPLOY_HALF",
        "reserve_message": "...",
        "alert_level": "RED"
    }
    """
    rt_cfg = config.get("recession_triggers", {})

    # Trigger 1: Unemployment
    unemp_threshold = rt_cfg.get("unemployment", {}).get("threshold", 4.8)
    unemp_firing = unemployment_rate > unemp_threshold

    # Trigger 2: Yield curve uninversion
    yc_cfg = rt_cfg.get("yield_curve", {})
    alert_on_uninversion = yc_cfg.get("alert_on_uninversion", True)
    yc_firing = alert_on_uninversion and yield_curve_uninverted

    # Trigger 3: Market drawdown
    dd_threshold = rt_cfg.get("market_drawdown", {}).get("threshold_pct", -20.0)
    dd_firing = drawdown_pct <= dd_threshold

    triggers_firing = sum([unemp_firing, yc_firing, dd_firing])
    reserve_action = RESERVE_ACTIONS.get(triggers_firing, "HOLD")
    alert_level = ALERT_LEVELS.get(triggers_firing, "GREEN")
    reserve_message = RESERVE_MESSAGES.get(reserve_action, "")

    return {
        "triggers_firing": triggers_firing,
        "trigger_detail": {
            "unemployment": {
                "firing": unemp_firing,
                "value": unemployment_rate,
                "threshold": unemp_threshold,
            },
            "yield_curve": {
                "firing": yc_firing,
                "uninverted": yield_curve_uninverted,
            },
            "drawdown": {
                "firing": dd_firing,
                "value": drawdown_pct,
                "threshold": dd_threshold,
            },
        },
        "reserve_action": reserve_action,
        "reserve_message": reserve_message,
        "alert_level": alert_level,
    }

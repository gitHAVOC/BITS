"""Weighted risk engine and tier-to-policy mapping.

Classification uses integer arithmetic only. The weighted total is computed in hundredths
of a score point (``impact*35 + complexity*25 + criticality*25 + history*15``), so the tier
boundaries at 40.00 and 70.00 are exact. A float that has been through ``*0.35`` is never
used to decide a tier (see CLAUDE.md invariant 1).
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

FACTORS: Tuple[str, ...] = ("impact", "complexity", "criticality", "history")

# Weights in percent. They must sum to 100 so the total is in hundredths of a score point.
WEIGHT_PERCENT: Dict[str, int] = {"impact": 35, "complexity": 25, "criticality": 25, "history": 15}
WEIGHTS: Dict[str, float] = {name: pct / 100 for name, pct in WEIGHT_PERCENT.items()}

# Tier thresholds in score points (inclusive lower bounds).
THRESHOLDS: Dict[str, int] = {"HIGH": 70, "MEDIUM": 40}
SCALE = 100  # hundredths per score point

RISK_LEVELS: Tuple[str, ...] = ("LOW", "MEDIUM", "HIGH")

CHECK_NAMES: Tuple[str, ...] = (
    "unit_tests",
    "configuration_validation",
    "dependency_validation",
    "integration_tests",
    "expanded_smoke_tests",
    "manual_approval",
)

POLICY: Dict[str, Tuple[str, ...]] = {
    "LOW": ("unit_tests", "configuration_validation"),
    "MEDIUM": (
        "unit_tests",
        "configuration_validation",
        "dependency_validation",
        "integration_tests",
    ),
    "HIGH": (
        "unit_tests",
        "configuration_validation",
        "dependency_validation",
        "integration_tests",
        "expanded_smoke_tests",
        "manual_approval",
    ),
}

assert sum(WEIGHT_PERCENT.values()) == SCALE


def _check_factor(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer, got {value!r}")
    if not 0 <= value <= 100:
        raise ValueError(f"{name} must be between 0 and 100, got {value}")
    return value


def risk_total(impact: int, complexity: int, criticality: int, history: int) -> int:
    """Weighted total in hundredths of a score point (0 to 10000)."""
    values = dict(zip(FACTORS, (impact, complexity, criticality, history)))
    return sum(_check_factor(name, values[name]) * WEIGHT_PERCENT[name] for name in FACTORS)


def classify_total(total: int) -> str:
    if total >= THRESHOLDS["HIGH"] * SCALE:
        return "HIGH"
    if total >= THRESHOLDS["MEDIUM"] * SCALE:
        return "MEDIUM"
    return "LOW"


def score_from_total(total: int) -> float:
    """Display score, rounded to 2 decimals. Never used for classification."""
    return round(total / SCALE, 2)


def calculate_risk(
    impact: int, complexity: int, criticality: int, history: int
) -> Tuple[float, str]:
    total = risk_total(impact, complexity, criticality, history)
    return score_from_total(total), classify_total(total)


def risk_breakdown(
    impact: int, complexity: int, criticality: int, history: int, *, config: Optional[dict] = None
) -> dict:
    """Per-factor weighted contributions, for reports and the dashboard."""
    values = dict(zip(FACTORS, (impact, complexity, criticality, history)))
    weights = config["weights"] if config else WEIGHT_PERCENT
    thresholds = config["thresholds"] if config else THRESHOLDS
    parts = {name: _check_factor(name, values[name]) * weights[name] for name in FACTORS}
    total = sum(parts.values())
    return {
        "factors": values,
        "weights": {k: v / SCALE for k, v in weights.items()},
        "contributions": {k: v / SCALE for k, v in parts.items()},
        "risk_score": score_from_total(total),
        "risk_level": next(
            (tier for tier in ("HIGH", "MEDIUM") if total >= thresholds[tier] * SCALE), "LOW"
        ),
        "thresholds": dict(thresholds),
    }


def required_checks(level: str) -> List[str]:
    if level not in POLICY:
        raise ValueError(f"Unknown risk level: {level}")
    return list(POLICY[level])


def get_policy(level: str) -> dict:
    return {
        "risk_level": level,
        "required_checks": required_checks(level),
        "manual_approval_required": level == "HIGH",
    }

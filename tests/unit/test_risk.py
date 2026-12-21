"""Risk engine: weighted score, exact tier boundaries, documented sample values."""

from __future__ import annotations

import random

import pytest

from app.risk import (
    THRESHOLDS,
    WEIGHTS,
    calculate_risk,
    classify_total,
    risk_breakdown,
    risk_total,
)


def integer_tier(impact: int, complexity: int, criticality: int, history: int) -> str:
    total = impact * 35 + complexity * 25 + criticality * 25 + history * 15
    if total >= 7000:
        return "HIGH"
    if total >= 4000:
        return "MEDIUM"
    return "LOW"


# --- Original v1.1 tests -------------------------------------------------


def test_low_risk() -> None:
    score, level = calculate_risk(10, 10, 10, 10)
    assert score == 10.0
    assert level == "LOW"


def test_medium_risk() -> None:
    score, level = calculate_risk(50, 50, 50, 50)
    assert score == 50.0
    assert level == "MEDIUM"


def test_high_risk() -> None:
    score, level = calculate_risk(90, 90, 90, 90)
    assert score == 90.0
    assert level == "HIGH"


def test_maximum_risk() -> None:
    score, level = calculate_risk(100, 100, 100, 100)
    assert score == 100.0
    assert level == "HIGH"


# --- Phase 1.1: exact boundaries ----------------------------------------


@pytest.mark.parametrize(
    ("factors", "expected_score", "expected_level"),
    [
        ((0, 0, 0, 0), 0.0, "LOW"),
        ((100, 100, 100, 100), 100.0, "HIGH"),
        ((99, 0, 21, 0), 39.9, "LOW"),
        ((100, 0, 20, 0), 40.0, "MEDIUM"),
        ((51, 15, 55, 31), 40.0, "MEDIUM"),  # float path gives 39.99999999999999
        ((92, 56, 79, 27), 70.0, "HIGH"),  # float path gives 69.99999999999999
        ((100, 100, 80, 0), 80.0, "HIGH"),
        ((100, 99, 61, 0), 75.0, "HIGH"),
        ((100, 76, 60, 0), 69.0, "MEDIUM"),
    ],
)
def test_boundary_classification(
    factors: tuple[int, int, int, int], expected_score: float, expected_level: str
) -> None:
    score, level = calculate_risk(*factors)
    assert score == expected_score
    assert level == expected_level


@pytest.mark.parametrize(
    ("total", "expected"),
    [
        (0, "LOW"),
        (3999, "LOW"),
        (4000, "MEDIUM"),
        (6999, "MEDIUM"),
        (7000, "HIGH"),
        (10000, "HIGH"),
    ],
)
def test_classify_total_hundredth_boundaries(total: int, expected: str) -> None:
    """39.99 LOW, 40.00 MEDIUM, 69.99 MEDIUM, 70.00 HIGH on the integer classifier."""
    assert classify_total(total) == expected


@pytest.mark.parametrize(
    ("total", "expected"),
    [(3995, "LOW"), (4000, "MEDIUM"), (6995, "MEDIUM"), (7000, "HIGH")],
)
def test_nearest_reachable_boundaries(total: int, expected: str) -> None:
    """Totals are multiples of 5, so 39.95 and 69.95 are the closest reachable scores below a
    threshold. Find a real factor vector for each and classify it end to end."""
    vector = next(
        (a, b, c, d)
        for a in range(101)
        for b in range(101)
        for c in (0, 50, 100)
        for d in range(101)
        if a * 35 + b * 25 + c * 25 + d * 15 == total
    )
    score, level = calculate_risk(*vector)
    assert score == total / 100
    assert level == expected


def test_every_reachable_total_is_a_multiple_of_five() -> None:
    assert all(w % 5 == 0 for w in (35, 25, 25, 15))


def test_score_and_tier_never_disagree() -> None:
    """A displayed score of 70.0 must never come with MEDIUM (the v1.1 symptom)."""
    for vector in [(92, 56, 79, 27), (51, 15, 55, 31), (92, 49, 80, 37), (61, 33, 38, 6)]:
        score, level = calculate_risk(*vector)
        if score >= THRESHOLDS["HIGH"]:
            assert level == "HIGH"
        elif score >= THRESHOLDS["MEDIUM"]:
            assert level == "MEDIUM"


def test_property_tier_matches_integer_arithmetic() -> None:
    rng = random.Random(20261221)
    for _ in range(300_000):
        vector = (
            rng.randint(0, 100),
            rng.randint(0, 100),
            rng.randint(0, 100),
            rng.randint(0, 100),
        )
        assert calculate_risk(*vector)[1] == integer_tier(*vector), vector


# --- Phase 1.2: documented sample values --------------------------------


@pytest.mark.parametrize(
    ("factors", "expected_score", "expected_level"),
    [
        ((20, 20, 20, 20), 20.0, "LOW"),
        ((60, 50, 50, 40), 52.0, "MEDIUM"),  # v1.1 doc wrongly says 51.5
        ((95, 90, 95, 90), 93.0, "HIGH"),  # v1.1 doc wrongly says 92.0
    ],
)
def test_documented_sample_scores(
    factors: tuple[int, int, int, int], expected_score: float, expected_level: str
) -> None:
    assert calculate_risk(*factors) == (expected_score, expected_level)


# --- Constants and helpers ----------------------------------------------


def test_weights_sum_to_one_and_match_formula() -> None:
    assert WEIGHTS == {"impact": 0.35, "complexity": 0.25, "criticality": 0.25, "history": 0.15}
    assert THRESHOLDS == {"HIGH": 70, "MEDIUM": 40}


def test_risk_total_is_integer_hundredths() -> None:
    assert risk_total(92, 56, 79, 27) == 7000
    assert isinstance(risk_total(1, 2, 3, 4), int)


def test_breakdown_contributions_sum_to_score() -> None:
    breakdown = risk_breakdown(60, 50, 50, 40)
    assert breakdown["contributions"] == {
        "impact": 21.0,
        "complexity": 12.5,
        "criticality": 12.5,
        "history": 6.0,
    }
    assert breakdown["risk_score"] == 52.0
    assert breakdown["risk_level"] == "MEDIUM"


@pytest.mark.parametrize("bad", [-1, 101, 50.5, True, "50"])
def test_out_of_range_factor_rejected(bad: object) -> None:
    with pytest.raises((ValueError, TypeError)):
        calculate_risk(bad, 10, 10, 10)  # type: ignore[arg-type]

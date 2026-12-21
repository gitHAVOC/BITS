"""Policy mapping by tier."""

from __future__ import annotations

import pytest

from app.risk import CHECK_NAMES, get_policy, required_checks


def test_low_policy() -> None:
    policy = get_policy("LOW")
    assert "unit_tests" in policy["required_checks"]
    assert "integration_tests" not in policy["required_checks"]
    assert policy["manual_approval_required"] is False


def test_medium_policy() -> None:
    policy = get_policy("MEDIUM")
    assert "integration_tests" in policy["required_checks"]
    assert policy["manual_approval_required"] is False


def test_high_policy() -> None:
    policy = get_policy("HIGH")
    assert "manual_approval" in policy["required_checks"]
    assert policy["manual_approval_required"] is True


def test_exact_policy_lists_are_nested() -> None:
    low, medium, high = (required_checks(t) for t in ("LOW", "MEDIUM", "HIGH"))
    assert low == ["unit_tests", "configuration_validation"]
    assert medium == [*low, "dependency_validation", "integration_tests"]
    assert high == [*medium, "expanded_smoke_tests", "manual_approval"]
    assert tuple(high) == CHECK_NAMES


def test_unknown_level_rejected() -> None:
    with pytest.raises(ValueError):
        get_policy("CRITICAL")

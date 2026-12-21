"""scripts/stats.py against closed forms and hand-computed values."""

from __future__ import annotations

import math

import pytest

from scripts import stats


@pytest.mark.parametrize("t", [-3.0, -0.5, 0.0, 0.7, 2.0, 12.7])
def test_t_cdf_matches_closed_forms(t: float) -> None:
    # df = 1 is the Cauchy distribution; df = 2 has a simple closed form.
    assert stats.t_cdf(t, 1) == pytest.approx(0.5 + math.atan(t) / math.pi, abs=1e-10)
    assert stats.t_cdf(t, 2) == pytest.approx(0.5 + t / (2 * math.sqrt(2 + t * t)), abs=1e-10)


@pytest.mark.parametrize(
    ("df", "expected"),
    [(1, 12.706204736), (4, 2.776445105), (9, 2.262157163), (29, 2.045229642)],
)
def test_t_ppf_textbook_quantiles(df: int, expected: float) -> None:
    assert stats.t_ppf(0.975, df) == pytest.approx(expected, abs=1e-6)


def test_t_p_value_at_critical_value_is_005() -> None:
    assert stats.t_two_sided_p(2.228138852, 10) == pytest.approx(0.05, abs=1e-7)


def test_summary_and_ci() -> None:
    s = stats.summarize([2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0])
    assert (s.n, s.mean) == (8, 5.0)
    assert s.sd == pytest.approx(2.138089935, abs=1e-9)
    half = 2.364624252 * 2.138089935 / math.sqrt(8)  # t(0.975, 7)
    assert s.ci95_low == pytest.approx(5.0 - half, abs=1e-6)
    assert s.ci95_high == pytest.approx(5.0 + half, abs=1e-6)
    assert stats.summarize([]).mean is None
    assert stats.summarize([3.0]).ci95_low is None


def test_paired_t_hand_computed() -> None:
    # diffs = [1, 2, 2, 3, 4]: mean 2.4, sd sqrt(1.3), t = 2.4 / (sqrt(1.3)/sqrt(5)), df 4
    n, md, sd, t, df, p = stats.paired_t([10, 12, 14, 16, 18], [9, 10, 12, 13, 14])
    assert (n, df) == (5, 4)
    assert md == pytest.approx(2.4)
    assert sd == pytest.approx(math.sqrt(1.3))
    assert t == pytest.approx(2.4 / (math.sqrt(1.3) / math.sqrt(5)))
    assert p == pytest.approx(2 * (1 - stats.t_cdf(t, 4)))
    assert 0.005 < p < 0.01


def test_paired_t_identical_samples() -> None:
    assert stats.paired_t([1, 2, 3], [1, 2, 3])[5] == 1.0


def test_wilcoxon_hand_computed_with_ties() -> None:
    # |d| = 1,2,2,3,4 -> ranks 1,2.5,2.5,4,5; W+ = 15; mu = 7.5;
    # var = 5*6*11/24 - (2^3-2)/48 = 13.625
    n, w, z, p = stats.wilcoxon([10, 12, 14, 16, 18], [9, 10, 12, 13, 14])
    assert (n, w) == (5, 15.0)
    assert z == pytest.approx(7.5 / math.sqrt(13.625))
    assert p == pytest.approx(math.erfc(z / math.sqrt(2)))


def test_wilcoxon_drops_zero_differences() -> None:
    n, w, _, _ = stats.wilcoxon([5, 5, 7, 9], [5, 5, 6, 10])
    assert n == 2
    assert w == 1.5  # |d| = 1, 1 -> ranks 1.5 each; only one positive


def test_part_e_formulas() -> None:
    assert stats.reduction_pct(10.0, 4.0) == pytest.approx(60.0)
    assert stats.reduction_pct(8.0, 8.0) == 0.0
    assert stats.reduction_pct(0.0, 1.0) is None
    assert stats.success_rate_pct(8, 10) == pytest.approx(80.0)
    assert stats.success_rate_pct(0, 0) is None

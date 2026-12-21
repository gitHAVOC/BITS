"""Statistics for the experiment harness, standard library only.

* Student's t distribution: CDF through the regularised incomplete beta function
  (continued fraction, Numerical Recipes ``betacf``), quantile by bisection.
* 95% confidence interval for a mean.
* Paired t-test and Wilcoxon signed-rank test (normal approximation with tie and zero
  handling: zero differences are dropped, the Wilcoxon 1945 convention).
* The two Part E formulas.

scipy would give the same numbers; it is not used, to keep the runtime dependency-free
(see docs/EVALUATION.md, "Statistical method").
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence


def mean(values: Sequence[float]) -> float:
    if not values:
        raise ValueError("mean of empty sequence")
    return sum(values) / len(values)


def stdev(values: Sequence[float]) -> float:
    """Sample standard deviation (n - 1)."""
    n = len(values)
    if n < 2:
        return 0.0
    m = mean(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / (n - 1))


# --- Student's t distribution ------------------------------------------------


def _betacf(a: float, b: float, x: float) -> float:
    max_iter, eps, fpmin = 300, 3e-16, 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    d = 1.0 / (d if abs(d) > fpmin else fpmin)
    h = d
    for m in range(1, max_iter + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > fpmin else fpmin)
        c = 1.0 + aa / c
        c = c if abs(c) > fpmin else fpmin
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        d = 1.0 / (d if abs(d) > fpmin else fpmin)
        c = 1.0 + aa / c
        c = c if abs(c) > fpmin else fpmin
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < eps:
            break
    return h


def betainc(a: float, b: float, x: float) -> float:
    """Regularised incomplete beta I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    log_front = (
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(1.0 - x)
    )
    front = math.exp(log_front)
    if x < (a + 1.0) / (a + b + 2.0):
        return front * _betacf(a, b, x) / a
    return 1.0 - front * _betacf(b, a, 1.0 - x) / b


def t_cdf(t: float, df: float) -> float:
    x = df / (df + t * t)
    tail = 0.5 * betainc(df / 2.0, 0.5, x)
    return 1.0 - tail if t >= 0 else tail


def t_two_sided_p(t: float, df: float) -> float:
    return min(1.0, 2.0 * (1.0 - t_cdf(abs(t), df)))


def t_ppf(p: float, df: float) -> float:
    """Quantile of Student's t by bisection (|error| < 1e-10)."""
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")
    lo, hi = -1e3, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2.0
        if t_cdf(mid, df) < p:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-12:
            break
    return (lo + hi) / 2.0


def normal_two_sided_p(z: float) -> float:
    return math.erfc(abs(z) / math.sqrt(2.0))


# --- Summaries and tests ------------------------------------------------------


@dataclass
class Summary:
    n: int
    mean: Optional[float]
    sd: Optional[float]
    ci95_low: Optional[float]
    ci95_high: Optional[float]


def summarize(values: Sequence[float]) -> Summary:
    n = len(values)
    if n == 0:
        return Summary(0, None, None, None, None)
    m = mean(values)
    if n == 1:
        return Summary(1, m, 0.0, None, None)
    sd = stdev(values)
    half = t_ppf(0.975, n - 1) * sd / math.sqrt(n)
    return Summary(n, m, sd, m - half, m + half)


@dataclass
class PairedTest:
    n: int
    mean_diff: Optional[float]
    sd_diff: Optional[float]
    t: Optional[float]
    df: Optional[int]
    p_t: Optional[float]
    wilcoxon_n: int
    wilcoxon_w: Optional[float]
    wilcoxon_z: Optional[float]
    p_wilcoxon: Optional[float]


def paired_t(baseline: Sequence[float], proposed: Sequence[float]) -> tuple:
    """(n, mean_diff, sd_diff, t, df, p) for diff = baseline - proposed."""
    if len(baseline) != len(proposed):
        raise ValueError("paired samples must have equal length")
    diffs = [b - p for b, p in zip(baseline, proposed)]
    n = len(diffs)
    if n < 2:
        return n, (diffs[0] if diffs else None), None, None, None, None
    md, sd = mean(diffs), stdev(diffs)
    if sd == 0.0:
        p = 1.0 if md == 0.0 else 0.0
        t = 0.0 if md == 0.0 else math.copysign(math.inf, md)
        return n, md, sd, t, n - 1, p
    t = md / (sd / math.sqrt(n))
    return n, md, sd, t, n - 1, t_two_sided_p(t, n - 1)


def _ranks(values: List[float]) -> List[float]:
    """Average ranks (1-based) with ties sharing the mean rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def wilcoxon(baseline: Sequence[float], proposed: Sequence[float]) -> tuple:
    """(n_nonzero, W+, z, p) with normal approximation and tie correction."""
    diffs = [b - p for b, p in zip(baseline, proposed) if b - p != 0]
    n = len(diffs)
    if n == 0:
        return 0, None, None, None
    abs_d = [abs(d) for d in diffs]
    ranks = _ranks(abs_d)
    w_plus = sum(r for r, d in zip(ranks, diffs) if d > 0)
    mu = n * (n + 1) / 4.0
    tie_term = 0.0
    for value in set(abs_d):
        t = abs_d.count(value)
        if t > 1:
            tie_term += t**3 - t
    sigma = math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0 - tie_term / 48.0)
    if sigma == 0:
        return n, w_plus, None, None
    z = (w_plus - mu) / sigma
    return n, w_plus, z, normal_two_sided_p(z)


def paired_tests(baseline: Sequence[float], proposed: Sequence[float]) -> PairedTest:
    n, md, sd, t, df, p_t = paired_t(baseline, proposed)
    wn, w, z, p_w = wilcoxon(baseline, proposed)
    return PairedTest(n, md, sd, t, df, p_t, wn, w, z, p_w)


# --- Part E formulas -----------------------------------------------------------


def reduction_pct(baseline: float, proposed: float) -> Optional[float]:
    """Validation Time Reduction (%) = ((Baseline - Proposed) / Baseline) x 100."""
    if baseline == 0:
        return None
    return (baseline - proposed) / baseline * 100.0


def success_rate_pct(successes: int, attempts: int) -> Optional[float]:
    """Deployment Success Rate (%) = Successful Deployments / Total Attempts x 100."""
    if attempts == 0:
        return None
    return successes / attempts * 100.0

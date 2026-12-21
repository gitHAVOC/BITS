"""PNG charts for benchmark results (matplotlib, dev-only dependency).

Static images on a white surface: experiments A, B, C use the first three slots of the
validated categorical palette (blue, orange, aqua), always in that order. Every chart has
a legend plus direct value labels, so identity never depends on colour alone.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

SERIES = {"A": "#257de0", "B": "#f47230", "C": "#00b894"}
NAMES = {"A": "A: conventional", "B": "B: risk-based", "C": "C: risk-based + verify/rollback"}
TEXT, TEXT_2, GRID = "#191919", "#666666", "#e6e6e6"
TIERS = ("LOW", "MEDIUM", "HIGH", "ALL")


def _style(ax: plt.Axes, title: str, ylabel: str, integer: bool = False) -> None:
    ax.set_title(title, loc="left", fontsize=12, color=TEXT, pad=34)
    ax.set_ylim(bottom=0)
    top = ax.get_ylim()[1]
    ax.set_ylim(0, top * 1.08)
    if integer:
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set_ylabel(ylabel, color=TEXT_2)
    ax.tick_params(colors=TEXT_2, length=0)
    ax.yaxis.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#bdbdbd")


def _grouped(
    ax: plt.Axes,
    categories: Sequence[str],
    experiments: Sequence[str],
    values: Dict[str, List[Optional[float]]],
    fmt: str,
    errors: Optional[Mapping[str, Sequence[Any]]] = None,
) -> None:
    width = 0.8 / max(1, len(experiments))
    for i, exp in enumerate(experiments):
        xs = [c + (i - (len(experiments) - 1) / 2) * width for c in range(len(categories))]
        ys = [v if v is not None else 0 for v in values[exp]]
        yerr = None
        if errors:
            lows = [
                max(0.0, y - (e[0] if e and e[0] is not None else y))
                for y, e in zip(ys, errors[exp])
            ]
            highs = [
                max(0.0, (e[1] if e and e[1] is not None else y) - y)
                for y, e in zip(ys, errors[exp])
            ]
            yerr = [lows, highs]
        bars = ax.bar(
            xs,
            ys,
            width=width,
            color=SERIES[exp],
            label=NAMES[exp],
            edgecolor="white",
            linewidth=2,
            yerr=yerr,
            error_kw={"ecolor": TEXT_2, "elinewidth": 1, "capsize": 3},
        )
        for bar, v in zip(bars, values[exp]):
            if v is not None:
                ax.annotate(
                    fmt.format(v),
                    (bar.get_x() + bar.get_width() / 2, bar.get_height()),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha="center",
                    va="bottom",
                    fontsize=8,
                    color=TEXT,
                )
    ax.set_xticks(range(len(categories)))
    ax.set_xticklabels(categories, color=TEXT)
    ax.legend(
        frameon=False,
        fontsize=9,
        labelcolor=TEXT,
        loc="lower left",
        bbox_to_anchor=(0, 1.0),
        ncol=len(experiments),
        borderaxespad=0.2,
    )


def _lookup(rows: Sequence[Dict], exp: str, tier: str, key: str) -> Optional[float]:
    for r in rows:
        if r["experiment"] == exp and r["tier"] == tier:
            return r[key]
    return None


def render_all(out_dir: Path, summary: Sequence[Dict], timing: Sequence[Dict]) -> List[str]:
    experiments = [e for e in ("A", "B", "C") if any(r["experiment"] == e for r in summary)]
    tiers = [t for t in TIERS if any(r["tier"] == t for r in summary)]
    files: List[str] = []

    def save(fig: plt.Figure, name: str) -> None:
        fig.tight_layout()
        fig.savefig(out_dir / name, dpi=150, facecolor="white")
        plt.close(fig)
        files.append(name)

    # Confidence intervals are drawn only when every group has n >= 5; with fewer runs the
    # t-quantile makes them so wide that they hide the means (they stay in timing.csv).
    show_ci = all((r["n"] or 0) >= 5 for r in timing)
    ci = {
        e: [
            (_lookup(timing, e, t, "ci95_low_s"), _lookup(timing, e, t, "ci95_high_s"))
            for t in tiers
        ]
        for e in experiments
    }
    fig, ax = plt.subplots(figsize=(9, 4.8))
    _grouped(
        ax,
        tiers,
        experiments,
        {e: [_lookup(timing, e, t, "mean_validation_s") for t in tiers] for e in experiments},
        "{:.2f}",
        ci if show_ci else None,
    )
    title = "Mean validation time per change"
    title += " (error bars: 95% CI)" if show_ci else " (n < 5 per group: CI not drawn)"
    _style(ax, title, "seconds")
    save(fig, "validation_time_by_tier.png")

    fig, ax = plt.subplots(figsize=(9, 4.8))
    _grouped(
        ax,
        tiers,
        experiments,
        {e: [_lookup(summary, e, t, "avg_checks_executed") for t in tiers] for e in experiments},
        "{:.2f}",
    )
    _style(ax, "Mean checks executed per change", "checks")
    save(fig, "checks_executed.png")

    fig, ax = plt.subplots(figsize=(9, 4.8))
    _grouped(
        ax,
        ["Actual (independent probe)", "As reported by the pipeline"],
        experiments,
        {
            e: [
                _lookup(summary, e, "ALL", "deployment_success_rate_pct"),
                _lookup(summary, e, "ALL", "pipeline_reported_success_rate_pct"),
            ]
            for e in experiments
        },
        "{:.1f}%",
    )
    _style(ax, "Deployment success rate, all tiers", "% of deployment attempts")
    ax.set_ylim(0, 112)
    save(fig, "deployment_success_rate.png")

    fig, ax = plt.subplots(figsize=(9, 4.8))
    keys = [
        ("verification_failures", "Verification failures"),
        ("rollback_attempts", "Rollback attempts"),
        ("rollback_successes", "Rollbacks verified"),
        ("unhealthy_after_pipeline", "Target unhealthy after run"),
    ]
    _grouped(
        ax,
        [label for _, label in keys],
        experiments,
        {e: [_lookup(summary, e, "ALL", k) for k, _ in keys] for e in experiments},
        "{:.0f}",
    )
    _style(ax, "Verification, rollback and end state, all tiers", "changes", integer=True)
    save(fig, "rollback_counts.png")
    return files

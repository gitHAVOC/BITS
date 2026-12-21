"""Aggregations for the summary and experiment reports (pure functions over rows)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional

from app.risk import RISK_LEVELS


def _avg(values: List[float]) -> Optional[float]:
    return round(sum(values) / len(values), 2) if values else None


def _pct(numerator: int, denominator: int) -> Optional[float]:
    return round(100.0 * numerator / denominator, 2) if denominator else None


def validation_averages(runs: Iterable[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    by_tier: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for run in runs:
        by_tier[run["risk_level"]].append(run)
    return {
        "validation_runs_by_tier": {t: len(by_tier[t]) for t in RISK_LEVELS if by_tier[t]},
        "avg_validation_ms_by_tier": {
            t: _avg([r["total_ms"] for r in by_tier[t]]) for t in RISK_LEVELS if by_tier[t]
        },
        "avg_checks_executed_by_tier": {
            t: _avg([r["executed"] for r in by_tier[t]]) for t in RISK_LEVELS if by_tier[t]
        },
    }


def experiment_metrics(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Part E metrics for one group of experiment runs."""
    n = len(rows)
    attempts = sum(1 for r in rows if r["deploy_attempted"])
    successes = sum(1 for r in rows if r["deploy_attempted"] and r["deploy_succeeded"])
    defects = [r for r in rows if r["injected_defect"]]
    detected = sum(1 for r in defects if r["defect_detected"])
    healthy_known = [r for r in rows if r["service_healthy_after"] is not None]
    return {
        "runs": n,
        "avg_validation_ms": _avg([r["validation_ms"] for r in rows]),
        "avg_validation_s": _avg([r["validation_ms"] / 1000 for r in rows]),
        "avg_checks_executed": _avg([r["checks_executed"] for r in rows]),
        "total_checks_executed": sum(r["checks_executed"] for r in rows),
        "failed_changes_detected": sum(1 for r in rows if r["validation_outcome"] == "FAILED"),
        "deploy_attempts": attempts,
        "deploy_successes": successes,
        "deployment_success_rate_pct": _pct(successes, attempts),
        "verification_failures": sum(1 for r in rows if r["verification_failed"]),
        "rollback_attempts": sum(1 for r in rows if r["rollback_attempted"]),
        "rollback_successes": sum(1 for r in rows if r["rollback_succeeded"]),
        "defects_injected": len(defects),
        "defects_detected": detected,
        "defects_missed": len(defects) - detected,
        "detection_rate_pct": _pct(detected, len(defects)),
        "unhealthy_after_pipeline": sum(1 for r in healthy_known if not r["service_healthy_after"]),
    }


def experiments_report(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_experiment: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_experiment[row["experiment"]].append(row)
    report: Dict[str, Any] = {"total_runs": len(rows), "experiments": {}}
    for experiment in sorted(by_experiment):
        group = by_experiment[experiment]
        report["experiments"][experiment] = {
            "overall": experiment_metrics(group),
            "by_tier": {
                tier: experiment_metrics([r for r in group if r["risk_level"] == tier])
                for tier in RISK_LEVELS
                if any(r["risk_level"] == tier for r in group)
            },
        }
    return report

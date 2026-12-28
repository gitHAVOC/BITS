"""Experiment harness for Experiments A, B and C (Part E of the specification).

The harness is a *client* of the framework: it registers every change, records every
validation result, approval and experiment run through the real HTTP API, and reads the
results back from ``/api/experiment-runs`` before writing any output.

  A  conventional validation (all six checks for every change); deploy without
     post-deployment verification or rollback
  B  risk-based validation (policy-driven); deploy without verification or rollback
  C  risk-based validation + post-deployment verification + automatic rollback

All three experiments use the *same* seeded change set (same factors, same injected
validation defects, same injected deployment faults), so comparisons are paired.

    python scripts/benchmark.py --runs 30 --seed 42                 # full run
    python scripts/benchmark.py --quick                              # CI smoke (2 per tier)

Outputs go to ``results/<timestamp>/`` (see docs/EVALUATION.md for every file).
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import json
import os
import platform
import random
import shlex
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Protocol, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.risk import RISK_LEVELS, calculate_risk
from scripts import deploy as deploy_mod
from scripts import stats
from scripts import validate as validate_mod
from scripts._common import REPO_ROOT, ApiClient, ScriptError, new_http

EXPERIMENTS = ("A", "B", "C")
FAULT_MODES = ("bad-health", "bad-version", "slow", "crash")
BASELINE_VERSION = "v1"
APPROVER = "benchmark-bot"

# Which check would catch an injected defect. An assumption of the synthetic workload,
# documented as a threat to validity in docs/EVALUATION.md.
DEFECT_WEIGHTS: Dict[str, float] = {
    "unit_tests": 0.35,
    "configuration_validation": 0.10,
    "dependency_validation": 0.15,
    "integration_tests": 0.25,
    "expanded_smoke_tests": 0.15,
}
# Centre of the factor distribution per tier (uniform range); factors ~ N(centre, 10).
TIER_CENTRES: Dict[str, Tuple[float, float]] = {
    "LOW": (8.0, 42.0),
    "MEDIUM": (40.0, 68.0),
    "HIGH": (70.0, 96.0),
}
FACTOR_SD = 10.0


# --- Workload ---------------------------------------------------------------------


@dataclass(frozen=True)
class ChangeSpec:
    index: int
    tier: str
    factors: Tuple[int, int, int, int]
    defect: Optional[str]
    fault: Optional[str]

    @property
    def version(self) -> str:
        base = f"v{self.index + 2}"
        return f"{base}-fault-{self.fault}" if self.fault else base

    @property
    def score(self) -> float:
        return calculate_risk(*self.factors)[0]


def _factors_for(tier: str, rng: random.Random) -> Tuple[int, int, int, int]:
    lo, hi = TIER_CENTRES[tier]
    while True:
        centre = rng.uniform(lo, hi)
        values = tuple(max(0, min(100, round(rng.gauss(centre, FACTOR_SD)))) for _ in range(4))
        if calculate_risk(*values)[1] == tier:
            return values  # type: ignore[return-value]


def _weighted_choice(rng: random.Random, weights: Dict[str, float]) -> str:
    names = sorted(weights)
    return rng.choices(names, weights=[weights[n] for n in names], k=1)[0]


def generate_workload(
    runs: int, seed: int, defect_rate: float, fault_rate: float
) -> List[ChangeSpec]:
    """``runs`` changes per tier; exactly round(rate * runs) defects/faults per tier.

    Every random stream is seeded from a string (deterministic across processes and
    Python versions), and streams are separate, so changing the defect rate does not
    change the factors.
    """
    if not 0 <= defect_rate <= 1 or not 0 <= fault_rate <= 1:
        raise ValueError("rates must be between 0 and 1")
    pending: List[Tuple[str, Tuple[int, int, int, int], Optional[str], Optional[str]]] = []
    for tier in RISK_LEVELS:
        factor_rng = random.Random(f"{seed}:factors:{tier}")
        defect_rng = random.Random(f"{seed}:defects:{tier}")
        fault_rng = random.Random(f"{seed}:faults:{tier}")
        factors = [_factors_for(tier, factor_rng) for _ in range(runs)]
        defect_idx = set(defect_rng.sample(range(runs), round(defect_rate * runs)))
        fault_idx = set(fault_rng.sample(range(runs), round(fault_rate * runs)))
        for i in range(runs):
            defect = _weighted_choice(defect_rng, DEFECT_WEIGHTS) if i in defect_idx else None
            fault = fault_rng.choice(FAULT_MODES) if i in fault_idx else None
            pending.append((tier, factors[i], defect, fault))
    random.Random(f"{seed}:order").shuffle(pending)
    return [ChangeSpec(i, *item) for i, item in enumerate(pending)]


# --- Deployment target ---------------------------------------------------------------


@dataclass
class DeployOutcome:
    exit_code: int
    duration_ms: int
    detection_ms: Optional[float] = None


class Target(Protocol):
    def reset(self) -> None: ...
    def deploy(self, version: str, verify: bool) -> DeployOutcome: ...
    def current_version(self) -> str: ...
    def healthy(self) -> bool: ...


class LiveTarget:
    """The real sample app, driven through scripts/deploy.py functions."""

    def __init__(
        self, url: str, verify_cfg: deploy_mod.VerifyConfig, oracle_timeout: float
    ) -> None:
        self.url = url
        self.cfg = verify_cfg
        self.oracle_timeout = oracle_timeout
        self.http = new_http()

    def reset(self) -> None:
        deploy_mod.write_file(deploy_mod.version_file(), BASELINE_VERSION)
        deploy_mod.write_file(deploy_mod.backup_file(), BASELINE_VERSION)

    def deploy(self, version: str, verify: bool) -> DeployOutcome:
        started = time.perf_counter()
        timing: dict = {}
        code = deploy_mod.deploy(version, self.url, self.cfg, skip_verify=not verify, timing=timing)
        return DeployOutcome(
            code, round((time.perf_counter() - started) * 1000), timing.get("detection_ms")
        )

    def current_version(self) -> str:
        return deploy_mod.read_file(deploy_mod.version_file(), BASELINE_VERSION) or BASELINE_VERSION

    def healthy(self) -> bool:
        """Independent oracle (not the pipeline's verifier): one probe, short timeout."""
        ok, _ = deploy_mod.check_once(
            self.http, self.url, self.current_version(), self.oracle_timeout
        )
        return ok


# --- One run ---------------------------------------------------------------------------


@dataclass
class HarnessConfig:
    runs: int = 30
    seed: int = 42
    experiments: Tuple[str, ...] = EXPERIMENTS
    defect_rate: float = 0.2
    fault_rate: float = 0.2
    run_label: str = "bench"
    extended: bool = False
    observations: List[dict] = field(default_factory=list)


@dataclass
class RunRecord:
    experiment: str
    spec: ChangeSpec
    change_id: int
    report: Any
    deploy_attempted: bool = False
    deploy_exit_code: Optional[int] = None
    deploy_ms: Optional[int] = None
    healthy_after: Optional[bool] = None
    deploy_succeeded: bool = False
    notes: List[str] = field(default_factory=list)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_one(
    experiment: str,
    spec: ChangeSpec,
    api: ApiClient,
    target: Target,
    cfg: HarnessConfig,
    runner: validate_mod.Runner,
    python: Optional[str],
    quiet: Callable[[str], None],
    approver_api: Optional[ApiClient] = None,
) -> RunRecord:
    from app.risk import risk_breakdown
    from app.settings import DEFAULT, RULES

    impact, complexity, criticality, history = spec.factors
    kind = list(RULES)[spec.index % len(RULES)] if cfg.extended else "General"
    environment = ("Testing", "Staging", "Development")[spec.index % 3]
    begin = time.perf_counter()
    change = api.post(
        "/api/changes",
        {
            "change_type": kind,
            "environment": environment,
            "title": f"{cfg.run_label} {experiment} #{spec.index}",
            "description": f"benchmark change {spec.index} ({spec.tier})",
            "impact": impact,
            "complexity": complexity,
            "criticality": criticality,
            "history": history,
        },
    )
    if change["risk_level"] != spec.tier:
        raise ScriptError(f"tier mismatch for spec {spec.index}: {change['risk_level']}")
    cid = int(change["change_id"])
    started = _now()
    mode = "conventional" if experiment == "A" else "risk-based"
    report = validate_mod.run_validation(
        cid,
        api,
        runner,
        python,
        out=quiet,
        mode=mode,
        inject=[spec.defect] if spec.defect else [],
    )
    record = RunRecord(experiment, spec, cid, report)
    detection = None
    overhead = (time.perf_counter() - begin) * 1000 - report.total_ms
    blocked = None
    if report.failed_check:
        blocked = not api.get(f"/api/changes/{cid}/gate")["allowed"]

    if report.failed_check is None:
        if "manual_approval" in report.planned:
            (approver_api or api).post(
                f"/api/changes/{cid}/approvals",
                {
                    "approver": APPROVER,
                    "decision": "APPROVED",
                    "justification": f"automated approval for benchmark {cfg.run_label}",
                },
            )
        with contextlib.redirect_stdout(io.StringIO()):  # keep the progress log readable
            gate_closed = deploy_mod.check_gate(cid, api) is not None
        if not gate_closed:
            with contextlib.redirect_stdout(io.StringIO()):
                outcome = target.deploy(spec.version, verify=(experiment == "C"))
            record.deploy_attempted = True
            record.deploy_exit_code = outcome.exit_code
            record.deploy_ms = outcome.duration_ms
            detection = outcome.detection_ms
        else:
            record.notes.append("gate closed")
    record.healthy_after = target.healthy()
    record.deploy_succeeded = bool(
        record.deploy_attempted
        and record.healthy_after
        and target.current_version() == spec.version
    )
    code = record.deploy_exit_code
    api.post(
        "/api/experiment-runs",
        {
            "experiment": experiment,
            "run_label": cfg.run_label,
            "change_id": cid,
            "started_at": started,
            "finished_at": _now(),
            "checks_planned": len(report.planned),
            "checks_executed": report.checks_executed,
            "validation_ms": report.total_ms,
            "validation_outcome": "FAILED" if report.failed_check else "PASSED",
            "deploy_attempted": record.deploy_attempted,
            "deploy_succeeded": record.deploy_succeeded,
            "verification_failed": code in (1, 2),
            "rollback_attempted": code in (1, 2),
            "rollback_succeeded": code == 1,
            "injected_defect": spec.defect,
            "defect_detected": bool(spec.defect and report.failed_check == spec.defect),
            "injected_fault": spec.fault,
            "service_healthy_after": record.healthy_after,
            "deploy_ms": record.deploy_ms,
            "notes": "; ".join(
                [
                    f"planned={','.join(report.planned)}",
                    f"spec_index={spec.index}",
                    f"version={spec.version}",
                    *record.notes,
                ]
            ),
        },
    )
    target.reset()
    applicable = {"unit_tests", "configuration_validation", *RULES[kind]}
    if spec.defect:
        applicable.add(spec.defect)
    executed = {o.check for o in report.outcomes if o.executed}
    equal = risk_breakdown(
        *spec.factors, config={**DEFAULT, "weights": dict.fromkeys(DEFAULT["weights"], 25)}
    )
    cfg.observations.append(
        {
            "experiment": experiment,
            "scenario": spec.index,
            "change_type": kind,
            "environment": environment,
            "tier": spec.tier,
            "equal_weight_tier": equal["risk_level"],
            "applicable": sorted(applicable),
            "executed": sorted(executed),
            "coverage_pct": round(100 * len(executed & applicable) / len(applicable), 2),
            "unnecessary_pct": round(100 * len(executed - applicable) / len(executed), 2)
            if executed
            else None,
            "failure_blocked": blocked,
            "detection_ms": detection,
            "registration_validation_overhead_ms": round(max(0, overhead), 2),
        }
    )
    return record


def run_experiments(
    cfg: HarnessConfig,
    api: ApiClient,
    target: Target,
    runner: validate_mod.Runner = validate_mod.run_command,
    python: Optional[str] = None,
    log: Callable[[str], None] = print,
    approver_api: Optional[ApiClient] = None,
) -> List[ChangeSpec]:
    workload = generate_workload(cfg.runs, cfg.seed, cfg.defect_rate, cfg.fault_rate)
    target.reset()
    total = len(workload) * len(cfg.experiments)
    done = 0
    # Interleaved (A, B, C for one change, then the next change) so that any drift in
    # machine load over the run affects the three experiments equally.
    for spec in workload:
        for experiment in cfg.experiments:
            rec = run_one(
                experiment, spec, api, target, cfg, runner, python, lambda _: None, approver_api
            )
            done += 1
            log(
                f"[{done}/{total}] {experiment} #{spec.index:>3} {spec.tier:<6} "
                f"checks={rec.report.checks_executed} {rec.report.total_ms:>6} ms "
                f"validation={'FAILED' if rec.report.failed_check else 'PASSED'}"
                f"{' defect=' + spec.defect if spec.defect else ''}"
                f"{' fault=' + spec.fault if spec.fault else ''}"
                f" deploy={rec.deploy_exit_code if rec.deploy_attempted else '-'}"
                f" healthy_after={rec.healthy_after}"
            )
    return workload


# --- Outputs ----------------------------------------------------------------------------

RAW_COLUMNS = [
    "experiment",
    "spec_index",
    "risk_level",
    "risk_score",
    "impact",
    "complexity",
    "criticality",
    "history",
    "change_id",
    "injected_defect",
    "defect_detected",
    "injected_fault",
    "version",
    "checks_planned",
    "checks_executed",
    "validation_ms",
    "validation_outcome",
    "deploy_attempted",
    "pipeline_reported_success",
    "deploy_succeeded",
    "verification_failed",
    "rollback_attempted",
    "rollback_succeeded",
    "service_healthy_after",
    "deploy_ms",
]
SUMMARY_COLUMNS = [
    "experiment",
    "tier",
    "runs",
    "checks_planned_total",
    "checks_executed_total",
    "avg_checks_executed",
    "failed_changes_detected",
    "deploy_attempts",
    "deploy_successes",
    "deployment_success_rate_pct",
    "pipeline_reported_successes",
    "pipeline_reported_success_rate_pct",
    "silent_bad_deployments",
    "verification_failures",
    "rollback_attempts",
    "rollback_successes",
    "unhealthy_after_pipeline",
    "defects_injected",
    "defects_detected",
    "defects_missed",
    "detection_rate_pct",
]
TIMING_COLUMNS = [
    "experiment",
    "tier",
    "n",
    "mean_validation_s",
    "sd_validation_s",
    "ci95_low_s",
    "ci95_high_s",
]
COMPARISON_COLUMNS = [
    "comparison",
    "tier",
    "n_pairs",
    "baseline_mean_s",
    "proposed_mean_s",
    "validation_time_reduction_pct",
    "mean_diff_s",
    "sd_diff_s",
    "t",
    "df",
    "p_t_test",
    "wilcoxon_n_nonzero",
    "wilcoxon_w_plus",
    "wilcoxon_z",
    "p_wilcoxon",
]
DEFECT_COLUMNS = [
    "experiment",
    "spec_index",
    "risk_level",
    "injected_defect",
    "detected",
    "check_was_planned",
    "change_id",
]


def _fmt(value: Any, digits: int = 2) -> Any:
    if value is None:
        return ""
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return value


def fetch_rows(api: ApiClient, run_label: str, workload: Sequence[ChangeSpec]) -> List[Dict]:
    """Read the experiment runs back from the API and join them with the workload spec."""
    by_index = {spec.index: spec for spec in workload}
    rows: List[Dict] = []
    for row in api.get("/api/experiment-runs", params={"run_label": run_label}):
        notes = dict(part.split("=", 1) for part in (row["notes"] or "").split("; ") if "=" in part)
        spec = by_index[int(notes["spec_index"])]
        rows.append(
            {
                "experiment": row["experiment"],
                "spec_index": spec.index,
                "risk_level": row["risk_level"],
                "risk_score": spec.score,
                "impact": spec.factors[0],
                "complexity": spec.factors[1],
                "criticality": spec.factors[2],
                "history": spec.factors[3],
                "change_id": row["change_id"],
                "injected_defect": row["injected_defect"],
                "defect_detected": bool(row["defect_detected"]),
                "injected_fault": row["injected_fault"],
                "version": notes.get("version", ""),
                "planned_names": notes.get("planned", "").split(","),
                "checks_planned": row["checks_planned"],
                "checks_executed": row["checks_executed"],
                "validation_ms": row["validation_ms"],
                "validation_outcome": row["validation_outcome"],
                "deploy_attempted": bool(row["deploy_attempted"]),
                "pipeline_reported_success": bool(
                    row["deploy_attempted"] and not row["verification_failed"]
                ),
                "deploy_succeeded": bool(row["deploy_succeeded"]),
                "verification_failed": bool(row["verification_failed"]),
                "rollback_attempted": bool(row["rollback_attempted"]),
                "rollback_succeeded": bool(row["rollback_succeeded"]),
                "service_healthy_after": (
                    None
                    if row["service_healthy_after"] is None
                    else bool(row["service_healthy_after"])
                ),
                "deploy_ms": row["deploy_ms"],
            }
        )
    rows.sort(key=lambda r: (r["experiment"], r["spec_index"]))
    return rows


def _groups(rows: List[Dict]) -> List[Tuple[str, str, List[Dict]]]:
    out = []
    for exp in sorted({r["experiment"] for r in rows}):
        exp_rows = [r for r in rows if r["experiment"] == exp]
        for tier in (*RISK_LEVELS, "ALL"):
            group = exp_rows if tier == "ALL" else [r for r in exp_rows if r["risk_level"] == tier]
            if group:
                out.append((exp, tier, group))
    return out


def summary_rows(rows: List[Dict]) -> List[Dict]:
    result = []
    for exp, tier, g in _groups(rows):
        attempts = sum(r["deploy_attempted"] for r in g)
        successes = sum(r["deploy_succeeded"] for r in g)
        reported = sum(r["pipeline_reported_success"] for r in g)
        defects = [r for r in g if r["injected_defect"]]
        detected = sum(r["defect_detected"] for r in defects)
        result.append(
            {
                "experiment": exp,
                "tier": tier,
                "runs": len(g),
                "checks_planned_total": sum(r["checks_planned"] for r in g),
                "checks_executed_total": sum(r["checks_executed"] for r in g),
                "avg_checks_executed": stats.mean([r["checks_executed"] for r in g]),
                "failed_changes_detected": sum(r["validation_outcome"] == "FAILED" for r in g),
                "deploy_attempts": attempts,
                "deploy_successes": successes,
                "deployment_success_rate_pct": stats.success_rate_pct(successes, attempts),
                "pipeline_reported_successes": reported,
                "pipeline_reported_success_rate_pct": stats.success_rate_pct(reported, attempts),
                "silent_bad_deployments": sum(
                    r["pipeline_reported_success"] and not r["service_healthy_after"] for r in g
                ),
                "verification_failures": sum(r["verification_failed"] for r in g),
                "rollback_attempts": sum(r["rollback_attempted"] for r in g),
                "rollback_successes": sum(r["rollback_succeeded"] for r in g),
                "unhealthy_after_pipeline": sum(r["service_healthy_after"] is False for r in g),
                "defects_injected": len(defects),
                "defects_detected": detected,
                "defects_missed": len(defects) - detected,
                "detection_rate_pct": stats.success_rate_pct(detected, len(defects)),
            }
        )
    return result


def timing_rows(rows: List[Dict]) -> List[Dict]:
    result = []
    for exp, tier, g in _groups(rows):
        s = stats.summarize([r["validation_ms"] / 1000 for r in g])
        result.append(
            {
                "experiment": exp,
                "tier": tier,
                "n": s.n,
                "mean_validation_s": s.mean,
                "sd_validation_s": s.sd,
                "ci95_low_s": s.ci95_low,
                "ci95_high_s": s.ci95_high,
            }
        )
    return result


def comparison_rows(rows: List[Dict]) -> List[Dict]:
    result = []
    baseline = {r["spec_index"]: r for r in rows if r["experiment"] == "A"}
    for proposed_exp in ("B", "C"):
        proposed = {r["spec_index"]: r for r in rows if r["experiment"] == proposed_exp}
        if not baseline or not proposed:
            continue
        for tier in (*RISK_LEVELS, "ALL"):
            keys = sorted(
                k
                for k in baseline.keys() & proposed.keys()
                if tier == "ALL" or baseline[k]["risk_level"] == tier
            )
            if not keys:
                continue
            a = [baseline[k]["validation_ms"] / 1000 for k in keys]
            b = [proposed[k]["validation_ms"] / 1000 for k in keys]
            test = stats.paired_tests(a, b)
            result.append(
                {
                    "comparison": f"{proposed_exp}_vs_A",
                    "tier": tier,
                    "n_pairs": len(keys),
                    "baseline_mean_s": stats.mean(a),
                    "proposed_mean_s": stats.mean(b),
                    "validation_time_reduction_pct": stats.reduction_pct(
                        stats.mean(a), stats.mean(b)
                    ),
                    "mean_diff_s": test.mean_diff,
                    "sd_diff_s": test.sd_diff,
                    "t": test.t,
                    "df": test.df,
                    "p_t_test": test.p_t,
                    "wilcoxon_n_nonzero": test.wilcoxon_n,
                    "wilcoxon_w_plus": test.wilcoxon_w,
                    "wilcoxon_z": test.wilcoxon_z,
                    "p_wilcoxon": test.p_wilcoxon,
                }
            )
    return result


def defect_rows(rows: List[Dict]) -> List[Dict]:
    from app.risk import required_checks

    out = []
    for r in rows:
        if not r["injected_defect"]:
            continue
        planned = r["experiment"] == "A" or r["injected_defect"] in r.get(
            "planned_names", required_checks(r["risk_level"])
        )
        out.append(
            {
                "experiment": r["experiment"],
                "spec_index": r["spec_index"],
                "risk_level": r["risk_level"],
                "injected_defect": r["injected_defect"],
                "detected": r["defect_detected"],
                "check_was_planned": planned,
                "change_id": r["change_id"],
            }
        )
    return out


def write_csv(
    path: Path,
    columns: Sequence[str],
    rows: Sequence[Dict],
    digits: Optional[Dict[str, int]] = None,
) -> None:
    if digits is None:
        digits = {}
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow([_fmt(row[c], digits.get(c, 2)) for c in columns])


def write_outputs(out_dir: Path, rows: List[Dict], charts: bool = True) -> Dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = summary_rows(rows)
    timing = timing_rows(rows)
    comparison = comparison_rows(rows)
    defects = defect_rows(rows)
    write_csv(out_dir / "raw_runs.csv", RAW_COLUMNS, rows)
    write_csv(out_dir / "summary.csv", SUMMARY_COLUMNS, summary)
    write_csv(out_dir / "timing.csv", TIMING_COLUMNS, timing, dict.fromkeys(TIMING_COLUMNS, 3))
    write_csv(
        out_dir / "comparison.csv",
        COMPARISON_COLUMNS,
        comparison,
        {
            "p_t_test": 6,
            "p_wilcoxon": 6,
            "t": 3,
            "wilcoxon_z": 3,
            "mean_diff_s": 3,
            "sd_diff_s": 3,
            "baseline_mean_s": 3,
            "proposed_mean_s": 3,
        },
    )
    write_csv(out_dir / "defects.csv", DEFECT_COLUMNS, defects)
    chart_files: List[str] = []
    if charts:
        try:
            from scripts import charts as charts_mod

            chart_files = charts_mod.render_all(out_dir, summary, timing)
        except ImportError:
            print("matplotlib not installed: charts skipped (pip install -r requirements-dev.txt)")
    return {
        "summary": summary,
        "timing": timing,
        "comparison": comparison,
        "defects": defects,
        "charts": chart_files,
    }


def _git_commit() -> Tuple[str, bool]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(REPO_ROOT),
            text=True,
            capture_output=True,
            check=True,
        ).stdout.strip()
        dirty = bool(
            subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=no"],
                cwd=str(REPO_ROOT),
                text=True,
                capture_output=True,
                check=True,
            ).stdout.strip()
        )
        return commit, dirty
    except (OSError, subprocess.CalledProcessError):
        return "unknown", False


def write_report(out_dir: Path, manifest: Dict[str, Any], outputs: Dict[str, Any]) -> None:
    """report.md: the generated numbers with the seed and command next to them."""
    lines = [
        f"# Benchmark results: {manifest['run_label']}",
        "",
        f"- Command: `{manifest['command']}`",
        f"- Seed: {manifest['seed']}; runs per tier: {manifest['runs_per_tier']}; "
        f"defect rate: {manifest['defect_rate']}; fault rate: {manifest['fault_rate']}",
        f"- Git commit: {manifest['git_commit']}{' (dirty)' if manifest['git_dirty'] else ''}; "
        f"Python {manifest['python']}; {manifest['platform']}",
        f"- Started {manifest['started_at']}, finished {manifest['finished_at']} "
        f"({manifest['wall_clock_s']:.0f} s)",
        "",
        "## Validation time (s)",
        "",
        "| Experiment | Tier | n | Mean | SD | 95% CI |",
        "|---|---|---|---|---|---|",
    ]
    for r in outputs["timing"]:
        ci = "" if r["ci95_low_s"] is None else f"{r['ci95_low_s']:.3f} to {r['ci95_high_s']:.3f}"
        lines.append(
            f"| {r['experiment']} | {r['tier']} | {r['n']} | "
            f"{r['mean_validation_s']:.3f} | {r['sd_validation_s']:.3f} | {ci} |"
        )
    lines += [
        "",
        "## Validation time reduction vs A (paired by change)",
        "",
        "| Comparison | Tier | Pairs | A mean (s) | Proposed mean (s) | Reduction % | "
        "t-test p | Wilcoxon p |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in outputs["comparison"]:
        lines.append(
            f"| {r['comparison']} | {r['tier']} | {r['n_pairs']} | {r['baseline_mean_s']:.3f} | "
            f"{r['proposed_mean_s']:.3f} | {_fmt(r['validation_time_reduction_pct'])} | "
            f"{_fmt(r['p_t_test'], 6) or 'n/a'} | {_fmt(r['p_wilcoxon'], 6) or 'n/a'} |"
        )
    lines += [
        "",
        "## Outcomes",
        "",
        "| Exp | Tier | Runs | Avg checks | Failed detected | Deploy attempts | "
        "Success % (actual) | Success % (pipeline view) | Silent bad deploys | "
        "Verification failures | Rollbacks (ok) | Unhealthy after | Defects detected |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in outputs["summary"]:
        lines.append(
            f"| {r['experiment']} | {r['tier']} | {r['runs']} | {r['avg_checks_executed']:.2f} | "
            f"{r['failed_changes_detected']} | {r['deploy_attempts']} | "
            f"{_fmt(r['deployment_success_rate_pct']) or 'n/a'} | "
            f"{_fmt(r['pipeline_reported_success_rate_pct']) or 'n/a'} | "
            f"{r['silent_bad_deployments']} | {r['verification_failures']} | "
            f"{r['rollback_attempts']} ({r['rollback_successes']}) | "
            f"{r['unhealthy_after_pipeline']} | "
            f"{r['defects_detected']}/{r['defects_injected']} |"
        )
    missed = [d for d in outputs["defects"] if not d["detected"]]
    lines += ["", "## Missed defects", ""]
    if missed:
        lines += [
            "| Experiment | Spec | Tier | Defect in | Check was planned |",
            "|---|---|---|---|---|",
        ]
        lines += [
            f"| {d['experiment']} | {d['spec_index']} | {d['risk_level']} | "
            f"{d['injected_defect']} | {'yes' if d['check_was_planned'] else 'no'} |"
            for d in missed
        ]
    else:
        lines.append("None.")
    if outputs["charts"]:
        lines += ["", "## Charts", ""] + [f"![{c}]({c})" for c in outputs["charts"]]
    (out_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


# --- CLI ---------------------------------------------------------------------------------


def parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Experiments A, B, C benchmark harness")
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Vary change types and evaluate their mandatory rules",
    )
    parser.add_argument(
        "--sample-only",
        action="store_true",
        help="Scope pytest suites to sample application checks",
    )
    parser.add_argument("--runs", type=int, default=None, help="changes per tier (default 30)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--experiments", default="A,B,C")
    parser.add_argument(
        "--defect-rate",
        type=float,
        default=None,
        help="fraction of changes per tier with an injected defect (0.2)",
    )
    parser.add_argument(
        "--fault-rate",
        type=float,
        default=None,
        help="fraction of changes per tier with a deployment fault (0.2)",
    )
    parser.add_argument("--out", default=None, help="output directory (results/<timestamp>/)")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="CI smoke: 2 changes per tier, defect and fault rate 0.5",
    )
    parser.add_argument("--verify-timeout", type=float, default=1.0)
    parser.add_argument("--verify-retries", type=int, default=1)
    parser.add_argument(
        "--slow-seconds",
        type=float,
        default=2.0,
        help="delay of the 'slow' fault (must exceed --verify-timeout)",
    )
    parser.add_argument("--no-charts", action="store_true")
    args = parser.parse_args(argv)
    args.runs = args.runs or (2 if args.quick else 30)
    args.defect_rate = (
        args.defect_rate if args.defect_rate is not None else (0.5 if args.quick else 0.2)
    )
    args.fault_rate = (
        args.fault_rate if args.fault_rate is not None else (0.5 if args.quick else 0.2)
    )
    experiments = tuple(e.strip().upper() for e in args.experiments.split(",") if e.strip())
    if not experiments or set(experiments) - set(EXPERIMENTS):
        parser.error("--experiments must be a comma-separated subset of A,B,C")
    args.experiments = experiments
    if args.slow_seconds <= args.verify_timeout:
        parser.error("--slow-seconds must exceed --verify-timeout")
    return args


def sample_runner(command: List[str]) -> Tuple[bool, str]:
    """Keep the paired study focused on the sample, excluding framework self-tests."""
    targets = {
        "unit": "tests/unit/test_sample_app.py",
        "integration": "tests/integration/test_v2.py::test_quote_and_store",
        "smoke": "tests/smoke/test_end_to_end.py::test_sample_app_root_and_health",
    }
    if command[-1] in targets and "pytest" in command:
        command = [*command[:-3], targets[command[-1]]]
    return validate_mod.run_command(command)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(args.out or REPO_ROOT / "results" / stamp)
    state = out_dir / "state"
    state.mkdir(parents=True, exist_ok=True)
    # The harness owns its own framework database and deployment target.
    os.environ.update(
        {
            "VERSION_FILE": str(state / "current_version.txt"),
            "BACKUP_FILE": str(state / "previous_version.txt"),
            "VERSION_HISTORY_FILE": str(state / "version_history.txt"),
        }
    )
    os.environ.pop("INJECT_FAILURE", None)
    os.environ.pop("FAULT_MODE", None)
    cfg = HarnessConfig(
        args.runs,
        args.seed,
        args.experiments,
        args.defect_rate,
        args.fault_rate,
        f"bench-{stamp}-s{args.seed}",
        extended=args.extended,
    )
    command = "python scripts/benchmark.py " + " ".join(
        shlex.quote(a) for a in (argv if argv is not None else sys.argv[1:])
    )
    started_at, t0 = _now(), time.time()
    commit, dirty = _git_commit()

    from app import auth
    from app.db import initialize_db
    from scripts._services import ManagedService

    # The harness's own framework runs with authentication on: one submitter key for the
    # pipeline steps and one approver key for benchmark-bot (approver identity = key).
    os.environ["DB_PATH"] = str(state / "framework.db")
    initialize_db()
    submitter_key = auth.create_key("benchmark-runner", "submitter", actor="benchmark")
    approver_key = auth.create_key(APPROVER, "approver", actor="benchmark")
    framework_env = {
        "DB_PATH": str(state / "framework.db"),
        "AUTH_ENABLED": "true",
        "RATE_LIMIT_PER_MINUTE": "100000",
    }
    sample_env = {
        "VERSION_FILE": os.environ["VERSION_FILE"],
        "FAULT_SLOW_SECONDS": str(args.slow_seconds),
    }
    # ExitStack rather than a parenthesised multi-item `with`, which needs Python 3.10.
    with contextlib.ExitStack() as stack:
        api_url = stack.enter_context(
            ManagedService("app.main", framework_env, str(state / "framework.log"))
        )
        sample_url = stack.enter_context(
            ManagedService("sample_app.main", sample_env, str(state / "sample_app.log"))
        )
        api = ApiClient(api_url, new_http(submitter_key), timeout=30)
        approver_api = ApiClient(api_url, new_http(approver_key), timeout=30)
        target = LiveTarget(
            sample_url,
            deploy_mod.VerifyConfig(
                retries=args.verify_retries, delay=0.1, timeout=args.verify_timeout
            ),
            oracle_timeout=args.verify_timeout,
        )
        print(
            f"Benchmark {cfg.run_label}: {cfg.runs} per tier x {len(cfg.experiments)} "
            f"experiments; framework {api_url}, target {sample_url}; output {out_dir}"
        )
        try:
            runner = sample_runner if args.sample_only else validate_mod.run_command
            workload = run_experiments(cfg, api, target, runner=runner, approver_api=approver_api)
            rows = fetch_rows(api, cfg.run_label, workload)
        except ScriptError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    (out_dir / "evaluation.json").write_text(
        json.dumps(cfg.observations, indent=2), encoding="utf-8"
    )
    outputs = write_outputs(out_dir, rows, charts=not args.no_charts)
    manifest = {
        "run_label": cfg.run_label,
        "command": command,
        "seed": cfg.seed,
        "runs_per_tier": cfg.runs,
        "experiments": list(cfg.experiments),
        "defect_rate": cfg.defect_rate,
        "fault_rate": cfg.fault_rate,
        "verify_timeout_s": args.verify_timeout,
        "verify_retries": args.verify_retries,
        "slow_fault_s": args.slow_seconds,
        "defect_weights": DEFECT_WEIGHTS,
        "tier_centres": TIER_CENTRES,
        "factor_sd": FACTOR_SD,
        "git_commit": commit,
        "git_dirty": dirty,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "started_at": started_at,
        "finished_at": _now(),
        "wall_clock_s": round(time.time() - t0, 1),
        "workload": [{**asdict(s), "version": s.version} for s in workload],
        "files": [
            "evaluation.json",
            "raw_runs.csv",
            "summary.csv",
            "timing.csv",
            "comparison.csv",
            "defects.csv",
            "report.md",
            *outputs["charts"],
        ],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    write_report(out_dir, manifest, outputs)
    print(f"Done in {manifest['wall_clock_s']} s. Results: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

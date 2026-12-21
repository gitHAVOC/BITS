"""Risk-based validation runner.

Fetches the change's policy from the framework API, runs only the checks that tier requires,
and records each result (with evidence and wall-clock duration) back to the API.

Modes:
  --mode risk-based     (default) run the checks the change's policy requires
  --mode conventional   run all six checks for every change (Experiment A baseline)

Test-only defect injection: ``INJECT_FAILURE=integration_tests`` (or ``--inject-failure``)
makes the named check(s) fail deterministically *after* they run, so detection can be
measured against known ground truth. Evidence is marked ``[TEST-ONLY INJECTED FAILURE]``.

Exit codes: 0 all checks passed, 1 a check failed, 2 usage or API error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.risk import CHECK_NAMES, required_checks
from scripts._common import REPO_ROOT, ApiClient, ScriptError, framework_url

EXIT_OK, EXIT_CHECK_FAILED, EXIT_ERROR = 0, 1, 2
MODES = ("risk-based", "conventional")
APPROVAL_CHECK = "manual_approval"
APPROVAL_EVIDENCE = "handled by pipeline approval gate"
SKIPPED_EVIDENCE = "skipped after earlier failure"
INJECTED_MARK = "[TEST-ONLY INJECTED FAILURE]"
EVIDENCE_LIMIT = 2000

Runner = Callable[[List[str]], Tuple[bool, str]]


@dataclass
class CheckOutcome:
    check: str
    status: str
    duration_ms: int
    executed: bool
    evidence: str = ""


@dataclass
class ValidationReport:
    change_id: int
    risk_level: str
    mode: str
    run_id: str
    planned: List[str]
    outcomes: List[CheckOutcome] = field(default_factory=list)

    @property
    def failed_check(self) -> Optional[str]:
        return next((o.check for o in self.outcomes if o.status == "FAILED"), None)

    @property
    def exit_code(self) -> int:
        return EXIT_CHECK_FAILED if self.failed_check else EXIT_OK

    @property
    def checks_executed(self) -> int:
        return sum(1 for o in self.outcomes if o.executed)

    @property
    def total_ms(self) -> int:
        return sum(o.duration_ms for o in self.outcomes)


def injected_checks(explicit: Optional[Iterable[str]] = None) -> FrozenSet[str]:
    raw = (
        list(explicit) if explicit is not None else os.environ.get("INJECT_FAILURE", "").split(",")
    )
    names = frozenset(name.strip() for name in raw if name.strip())
    unknown = names - set(CHECK_NAMES)
    if unknown:
        raise ScriptError(f"INJECT_FAILURE names unknown check(s): {', '.join(sorted(unknown))}")
    return names


def resolve_python() -> str:
    """Interpreter for the checks: the project venv, so `pip check` ignores global packages."""
    explicit = os.environ.get("VALIDATION_PYTHON")
    if explicit:
        return explicit
    if sys.prefix != sys.base_prefix:  # already running inside a virtual environment
        return sys.executable
    for venv in (".venv", "venv"):
        for candidate in (
            REPO_ROOT / venv / "bin" / "python",
            REPO_ROOT / venv / "Scripts" / "python.exe",
        ):
            if candidate.exists():
                return str(candidate)
    return sys.executable


def check_commands(python: str) -> Dict[str, List[str]]:
    pytest = [python, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]
    return {
        "unit_tests": [*pytest, "-m", "unit"],
        "configuration_validation": [
            python,
            "-m",
            "compileall",
            "-q",
            "app",
            "sample_app",
            "scripts",
            "tests",
        ],
        "dependency_validation": [python, "-m", "pip", "check"],
        "integration_tests": [*pytest, "-m", "integration"],
        "expanded_smoke_tests": [*pytest, "-m", "smoke"],
    }


def run_command(command: List[str]) -> Tuple[bool, str]:
    timeout = float(os.environ.get("VALIDATION_TIMEOUT", "900"))
    try:
        result = subprocess.run(
            command, text=True, capture_output=True, cwd=str(REPO_ROOT), timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return False, f"timed out after {timeout:.0f}s: {' '.join(command)}"
    except OSError as exc:
        return False, f"could not start {command[0]}: {exc}"
    return result.returncode == 0, (result.stdout + result.stderr)


def last_line(text: str) -> str:
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    return lines[-1] if lines else "no output"


def plan_checks(policy_checks: Sequence[str], mode: str) -> List[str]:
    if mode == "conventional":
        return list(CHECK_NAMES)
    return list(policy_checks)


def build_plan(checks: Sequence[str]) -> List[Tuple[str, str]]:
    """(check, action) pairs. Action is 'run' or 'approval-gate'."""
    return [(c, "approval-gate" if c == APPROVAL_CHECK else "run") for c in checks]


def run_validation(
    change_id: int,
    api: ApiClient,
    runner: Runner = run_command,
    python: Optional[str] = None,
    out: Callable[[str], None] = print,
    mode: str = "risk-based",
    inject: Optional[Iterable[str]] = None,
) -> ValidationReport:
    if mode not in MODES:
        raise ScriptError(f"unknown mode {mode!r}; use one of {', '.join(MODES)}")
    inject_set = injected_checks(inject)
    policy = api.get(f"/api/changes/{change_id}/policy")
    checks = plan_checks(policy["required_checks"], mode)
    report = ValidationReport(change_id, policy["risk_level"], mode, uuid.uuid4().hex, checks)
    out(f"Risk level: {policy['risk_level']}")
    out(f"Mode: {mode}")
    out(f"Required checks: {', '.join(checks)}")
    if inject_set:
        out(f"WARNING: test-only failure injection active for: {', '.join(sorted(inject_set))}")
    commands = check_commands(python or resolve_python())

    def record(outcome: CheckOutcome) -> None:
        api.post(
            f"/api/changes/{change_id}/validation-runs",
            {
                "check_name": outcome.check,
                "status": outcome.status,
                "evidence": outcome.evidence[-EVIDENCE_LIMIT:],
                "duration_ms": outcome.duration_ms,
                "mode": mode,
                "run_id": report.run_id,
            },
        )
        report.outcomes.append(outcome)
        timing = f" ({outcome.duration_ms} ms)" if outcome.executed else ""
        out(f"{outcome.check}: {outcome.status}{timing}")

    for check, action in build_plan(checks):
        if report.failed_check is not None:
            record(CheckOutcome(check, "SKIPPED", 0, False, SKIPPED_EVIDENCE))
            continue
        if action == "approval-gate":
            record(CheckOutcome(check, "SKIPPED", 0, False, APPROVAL_EVIDENCE))
            continue
        if check not in commands:
            raise ScriptError(f"unknown validation check in policy: {check}")
        started = time.perf_counter()
        passed, evidence = runner(commands[check])
        duration_ms = round((time.perf_counter() - started) * 1000)
        if check in inject_set:
            passed = False
            evidence = (
                f"{INJECTED_MARK} defect injected into {check} via INJECT_FAILURE\n{evidence}"
            )
        if check == "dependency_validation":
            out(f"pip check output: {last_line(evidence)}")
        record(CheckOutcome(check, "PASSED" if passed else "FAILED", duration_ms, True, evidence))
        if not passed:
            reason = INJECTED_MARK if check in inject_set else last_line(evidence)
            out(f"FAILED: {check}: {reason}")
    out(f"Validation time: {report.total_ms} ms, checks executed: {report.checks_executed}")
    return report


def print_dry_run(
    change_id: int, api: Optional[ApiClient], risk_level: Optional[str], mode: str
) -> int:
    if risk_level:
        level = risk_level.upper()
        policy_checks = required_checks(level)
    else:
        assert api is not None
        policy = api.get(f"/api/changes/{change_id}/policy")  # read-only
        policy_checks, level = policy["required_checks"], policy["risk_level"]
    commands = check_commands(resolve_python())
    print(
        f"DRY RUN for change {change_id} (risk level {level}, mode {mode}); "
        "nothing will be executed"
    )
    for check, action in build_plan(plan_checks(policy_checks, mode)):
        detail = APPROVAL_EVIDENCE if action == "approval-gate" else " ".join(commands[check])
        print(f"  {check}: {detail}")
    return EXIT_OK


def parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Risk-Based Validation Runner")
    parser.add_argument("--change-id", required=True, type=int)
    parser.add_argument("--api-url", help="framework base URL (overrides FRAMEWORK_URL)")
    parser.add_argument("--mode", choices=MODES, default="risk-based")
    parser.add_argument("--dry-run", action="store_true", help="print the plan, run nothing")
    parser.add_argument(
        "--risk-level",
        choices=["LOW", "MEDIUM", "HIGH", "low", "medium", "high"],
        help="with --dry-run: plan offline for this tier instead of asking the API",
    )
    parser.add_argument(
        "--inject-failure",
        action="append",
        metavar="CHECK",
        help="TEST-ONLY: force this check to fail after running (repeatable; or INJECT_FAILURE)",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None, http: object = None) -> int:
    args = parse_args(argv)
    try:
        api = ApiClient(framework_url(args.api_url), http)
        if args.dry_run:
            return print_dry_run(
                args.change_id, None if args.risk_level else api, args.risk_level, args.mode
            )
        report = run_validation(args.change_id, api, mode=args.mode, inject=args.inject_failure)
        return report.exit_code
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())

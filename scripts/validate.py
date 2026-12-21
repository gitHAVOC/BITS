"""Risk-based validation runner.

Fetches the change's policy from the framework API, runs only the checks that tier requires,
and records each result (with evidence) back to the API.

Exit codes: 0 all checks passed, 1 a check failed, 2 usage or API error.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import REPO_ROOT, ApiClient, ScriptError, framework_url

EXIT_OK, EXIT_CHECK_FAILED, EXIT_ERROR = 0, 1, 2
APPROVAL_CHECK = "manual_approval"
APPROVAL_EVIDENCE = "handled by pipeline approval gate"
SKIPPED_EVIDENCE = "skipped after earlier failure"
EVIDENCE_LIMIT = 2000

Runner = Callable[[List[str]], Tuple[bool, str]]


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


def build_plan(checks: Sequence[str]) -> List[Tuple[str, str]]:
    """(check, action) pairs. Action is 'run' or 'approval-gate'."""
    return [(c, "approval-gate" if c == APPROVAL_CHECK else "run") for c in checks]


def run_validation(
    change_id: int,
    api: ApiClient,
    runner: Runner = run_command,
    python: Optional[str] = None,
    out: Callable[[str], None] = print,
) -> int:
    policy = api.get(f"/api/changes/{change_id}/policy")
    checks: List[str] = policy["required_checks"]
    out(f"Risk level: {policy['risk_level']}")
    out(f"Required checks: {', '.join(checks)}")
    commands = check_commands(python or resolve_python())

    def record(check: str, status: str, evidence: str) -> None:
        api.post(
            f"/api/changes/{change_id}/validation-runs",
            {"check_name": check, "status": status, "evidence": evidence[-EVIDENCE_LIMIT:]},
        )
        out(f"{check}: {status}")

    failed: Optional[str] = None
    for check, action in build_plan(checks):
        if failed is not None:
            record(check, "SKIPPED", SKIPPED_EVIDENCE)
            continue
        if action == "approval-gate":
            record(check, "SKIPPED", APPROVAL_EVIDENCE)
            continue
        if check not in commands:
            raise ScriptError(f"unknown validation check in policy: {check}")
        passed, evidence = runner(commands[check])
        if check == "dependency_validation":
            out(f"pip check output: {last_line(evidence)}")
        record(check, "PASSED" if passed else "FAILED", evidence)
        if not passed:
            failed = check
            out(f"FAILED: {check}: {last_line(evidence)}")
    return EXIT_CHECK_FAILED if failed else EXIT_OK


def print_dry_run(change_id: int, api: Optional[ApiClient], risk_level: Optional[str]) -> int:
    if risk_level:
        from app.risk import required_checks

        checks = required_checks(risk_level.upper())
        level = risk_level.upper()
    else:
        assert api is not None
        policy = api.get(f"/api/changes/{change_id}/policy")  # read-only
        checks, level = policy["required_checks"], policy["risk_level"]
    commands = check_commands(resolve_python())
    print(f"DRY RUN for change {change_id} (risk level {level}); nothing will be executed")
    for check, action in build_plan(checks):
        detail = APPROVAL_EVIDENCE if action == "approval-gate" else " ".join(commands[check])
        print(f"  {check}: {detail}")
    return EXIT_OK


def parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Risk-Based Validation Runner")
    parser.add_argument("--change-id", required=True, type=int)
    parser.add_argument("--api-url", help="framework base URL (overrides FRAMEWORK_URL)")
    parser.add_argument("--dry-run", action="store_true", help="print the plan, run nothing")
    parser.add_argument(
        "--risk-level",
        choices=["LOW", "MEDIUM", "HIGH", "low", "medium", "high"],
        help="with --dry-run: plan offline for this tier instead of asking the API",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None, http: object = None) -> int:
    args = parse_args(argv)
    try:
        api = ApiClient(framework_url(args.api_url), http)
        if args.dry_run:
            return print_dry_run(args.change_id, None if args.risk_level else api, args.risk_level)
        return run_validation(args.change_id, api)
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())

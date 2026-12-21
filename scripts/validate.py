import argparse
import os
import subprocess
import sys
import requests

BASE_URL = os.getenv("FRAMEWORK_URL", "http://127.0.0.1:8000")


def run_command(command: list[str]) -> tuple[bool, str]:
    result = subprocess.run(command, text=True, capture_output=True)
    return result.returncode == 0, result.stdout + result.stderr


def record_result(change_id: int, check: str, passed: bool, evidence: str) -> bool:
    status = "PASSED" if passed else "FAILED"
    response = requests.post(
        f"{BASE_URL}/api/changes/{change_id}/validation-runs",
        json={
            "check_name": check,
            "status": status,
            "evidence": evidence[-2000:]
        },
        timeout=10
    )
    response.raise_for_status()
    print(f"{check}: {status}")
    return passed


def execute(change_id: int, check: str, command: list[str]) -> None:
    passed, evidence = run_command(command)
    record_result(change_id, check, passed, evidence)
    if not passed:
        raise RuntimeError(f"Validation failed: {check}\n{evidence}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Risk-Based Validation Runner")
    parser.add_argument("--change-id", required=True, type=int)
    args = parser.parse_args()

    response = requests.get(f"{BASE_URL}/api/changes/{args.change_id}/policy", timeout=10)
    response.raise_for_status()
    policy = response.json()
    checks = policy["required_checks"]

    print("Risk level:", policy["risk_level"])
    print("Required checks:", checks)

    commands = {
        "unit_tests": [
            sys.executable, "-m", "pytest", "tests", "-k", "risk or policy", "-q"
        ],
        "configuration_validation": [
            sys.executable, "-m", "compileall", "-q", "app", "sample_app", "scripts", "tests"
        ],
        "dependency_validation": [
            sys.executable, "-m", "pip", "check"
        ],
        "integration_tests": [
            sys.executable, "-m", "pytest", "tests", "-k", "api", "-q"
        ],
        "expanded_smoke_tests": [
            sys.executable, "-m", "pytest", "tests", "-q"
        ]
    }

    for check in checks:
        if check == "manual_approval":
            continue
        if check not in commands:
            raise RuntimeError(f"Unknown validation check: {check}")
        execute(args.change_id, check, commands[check])


if __name__ == "__main__":
    main()

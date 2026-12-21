"""scripts/validate.py against the real API (TestClient), with a fake command runner."""

from __future__ import annotations

import functools
import operator
from typing import List, Tuple

import pytest
from fastapi.testclient import TestClient

from scripts import validate as v
from scripts._common import ApiClient


class FakeRunner:
    def __init__(self, fail: Tuple[str, ...] = ()) -> None:
        self.fail = fail
        self.ran: List[str] = []

    def __call__(self, command: List[str]) -> Tuple[bool, str]:
        check = next(name for name, cmd in v.check_commands("py").items() if cmd[1:] == command[1:])
        self.ran.append(check)
        if check in self.fail:
            return False, f"output line\n1 failed, 3 passed in 0.2s ({check})"
        return True, f"ok ({check})"


def history(client: TestClient, cid: int) -> List[Tuple[str, str, str]]:
    rows = client.get(f"/api/changes/{cid}/validation-runs").json()
    return [(r["check_name"], r["status"], r["evidence"]) for r in reversed(rows)]


@pytest.mark.parametrize(
    ("tier", "expected"),
    [
        ("LOW", ["unit_tests", "configuration_validation"]),
        (
            "MEDIUM",
            [
                "unit_tests",
                "configuration_validation",
                "dependency_validation",
                "integration_tests",
            ],
        ),
        (
            "HIGH",
            [
                "unit_tests",
                "configuration_validation",
                "dependency_validation",
                "integration_tests",
                "expanded_smoke_tests",
            ],
        ),
    ],
)
def test_runs_only_policy_checks(
    client: TestClient, make_change, tier: str, expected: List[str]
) -> None:
    cid = make_change(tier)["change_id"]
    runner = FakeRunner()
    rc = v.run_validation(cid, ApiClient("http://testserver", client), runner, "py")
    assert rc == v.EXIT_OK
    assert runner.ran == expected


def test_manual_approval_recorded_as_skipped(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    v.run_validation(cid, ApiClient("http://testserver", client), FakeRunner(), "py")
    assert history(client, cid)[-1] == ("manual_approval", "SKIPPED", v.APPROVAL_EVIDENCE)


def test_failure_skips_remaining_and_exits_1(
    client: TestClient, make_change, capsys: pytest.CaptureFixture
) -> None:
    cid = make_change("HIGH")["change_id"]
    runner = FakeRunner(fail=("dependency_validation",))
    rc = v.run_validation(cid, ApiClient("http://testserver", client), runner, "py")
    assert rc == v.EXIT_CHECK_FAILED
    assert runner.ran == ["unit_tests", "configuration_validation", "dependency_validation"]
    statuses = [(c, s) for c, s, _ in history(client, cid)]
    assert statuses == [
        ("unit_tests", "PASSED"),
        ("configuration_validation", "PASSED"),
        ("dependency_validation", "FAILED"),
        ("integration_tests", "SKIPPED"),
        ("expanded_smoke_tests", "SKIPPED"),
        ("manual_approval", "SKIPPED"),
    ]
    assert history(client, cid)[3][2] == v.SKIPPED_EVIDENCE
    out = capsys.readouterr().out
    assert "FAILED: dependency_validation: 1 failed, 3 passed" in out
    assert "Traceback" not in out


def test_main_unknown_change_one_line_error(
    client: TestClient, capsys: pytest.CaptureFixture
) -> None:
    rc = v.main(["--change-id", "999", "--api-url", "http://testserver"], http=client)
    assert rc == v.EXIT_ERROR
    err = capsys.readouterr().err.strip()
    assert err.startswith("error: GET /api/changes/999/policy -> HTTP 404")
    assert len(err.splitlines()) == 1


def test_main_unreachable_api(capsys: pytest.CaptureFixture) -> None:
    rc = v.main(["--change-id", "1", "--api-url", "http://127.0.0.1:9"])
    assert rc == v.EXIT_ERROR
    assert "cannot reach framework API at http://127.0.0.1:9" in capsys.readouterr().err


def test_dry_run_offline_calls_nothing(capsys: pytest.CaptureFixture) -> None:
    rc = v.main(
        ["--change-id", "1", "--dry-run", "--risk-level", "HIGH", "--api-url", "http://127.0.0.1:9"]
    )
    assert rc == v.EXIT_OK
    out = capsys.readouterr().out
    assert "DRY RUN" in out
    assert "manual_approval: handled by pipeline approval gate" in out
    assert "-m smoke" in out


def test_dry_run_records_nothing(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    assert (
        v.main(
            ["--change-id", str(cid), "--dry-run", "--api-url", "http://testserver"], http=client
        )
        == v.EXIT_OK
    )
    assert client.get(f"/api/changes/{cid}/validation-runs").json() == []


def test_api_url_flag_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts._common import framework_url

    monkeypatch.setenv("FRAMEWORK_URL", "http://env:1")
    assert framework_url("http://flag:2/") == "http://flag:2"
    assert framework_url(None) == "http://env:1"


def test_check_commands_select_by_marker() -> None:
    cmds = v.check_commands("python")
    assert cmds["unit_tests"][-2:] == ["-m", "unit"]
    assert cmds["integration_tests"][-2:] == ["-m", "integration"]
    assert cmds["expanded_smoke_tests"][-2:] == ["-m", "smoke"]
    assert "-k" not in functools.reduce(operator.iadd, cmds.values(), [])


def test_resolve_python_prefers_explicit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VALIDATION_PYTHON", "/opt/py")
    assert v.resolve_python() == "/opt/py"

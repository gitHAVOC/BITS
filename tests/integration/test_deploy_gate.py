"""deploy.py --change-id: the gate is enforced, overrides are loud and audited."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from scripts import deploy as d
from scripts import fwctl

BASE = ["--api-url", "http://testserver"]


@pytest.fixture
def no_real_deploy(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(
        d, "deploy", lambda version, url, cfg, skip_verify=False: calls.append(version) or 0
    )
    return calls


def test_closed_gate_refuses_with_exit_3(
    client: TestClient, make_change, no_real_deploy: list, capsys: pytest.CaptureFixture
) -> None:
    cid = make_change("HIGH")["change_id"]
    rc = d.main(["deploy", "--change-id", str(cid), *BASE], http=client)
    assert rc == d.EXIT_GATE_DENIED
    assert no_real_deploy == []
    assert "gate closed" in capsys.readouterr().out


def test_open_gate_deploys(client: TestClient, make_change, no_real_deploy: list) -> None:
    cid = make_change("LOW")["change_id"]
    for check in ("unit_tests", "configuration_validation"):
        client.post(
            f"/api/changes/{cid}/validation-runs", json={"check_name": check, "status": "PASSED"}
        )
    assert d.main(["deploy", "--version", "v7", "--change-id", str(cid), *BASE], http=client) == 0
    assert no_real_deploy == ["v7"]


def test_force_with_reason_overrides_and_audits(
    client: TestClient,
    make_change,
    no_real_deploy: list,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    monkeypatch.setenv("DEPLOY_ACTOR", "ops-lead")
    cid = make_change("HIGH")["change_id"]
    rc = d.main(
        ["deploy", "--change-id", str(cid), "--force", "--reason", "Sev1 outage hotfix", *BASE],
        http=client,
    )
    assert rc == 0
    assert no_real_deploy == ["v2"]
    assert "GATE OVERRIDDEN by ops-lead" in capsys.readouterr().out
    event = client.get(f"/api/changes/{cid}/audit").json()[-1]
    assert event["event"] == "GATE_OVERRIDDEN"
    assert json.loads(event["details"])["reason"] == "Sev1 outage hotfix"


def test_force_without_reason_is_usage_error(no_real_deploy: list) -> None:
    with pytest.raises(SystemExit) as exc:
        d.main(["deploy", "--change-id", "1", "--force"])
    assert exc.value.code == 2


def test_gate_fails_closed_when_api_down(no_real_deploy: list) -> None:
    rc = d.main(["deploy", "--change-id", "1", "--api-url", "http://127.0.0.1:9"])
    assert rc == d.EXIT_GATE_DENIED
    assert no_real_deploy == []


def test_fwctl_gate_and_approve(client: TestClient, make_change) -> None:
    cid = str(make_change("HIGH")["change_id"])
    for check in (
        "unit_tests",
        "configuration_validation",
        "dependency_validation",
        "integration_tests",
        "expanded_smoke_tests",
    ):
        client.post(
            f"/api/changes/{cid}/validation-runs", json={"check_name": check, "status": "PASSED"}
        )
    assert fwctl.main([*BASE, "gate", "--change-id", cid], http=client) == 3
    assert (
        fwctl.main(
            [
                *BASE,
                "approve",
                "--change-id",
                cid,
                "--approver",
                "jenkins-user",
                "--decision",
                "APPROVED",
                "--justification",
                "CAB ok",
            ],
            http=client,
        )
        == 0
    )
    assert fwctl.main([*BASE, "gate", "--change-id", cid], http=client) == 0


def test_fwctl_approve_reads_free_text_from_env(
    client: TestClient, make_change, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = str(make_change("HIGH")["change_id"])
    monkeypatch.setenv("APPROVAL_APPROVER", "jenkins:carol")
    monkeypatch.setenv("APPROVAL_JUSTIFICATION", 'Risky "quote" $(rm -rf /)')
    assert (
        fwctl.main([*BASE, "approve", "--change-id", cid, "--decision", "REJECTED"], http=client)
        == 0
    )
    latest = client.get(f"/api/changes/{cid}/approvals").json()[0]
    assert latest["approver"] == "jenkins:carol"
    assert latest["justification"] == 'Risky "quote" $(rm -rf /)'

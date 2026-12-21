"""Endpoints behind the test console: config, whoami, risk preview, target status, jobs."""

from __future__ import annotations

import json
import sys
from typing import Dict, List

import pytest
from fastapi.testclient import TestClient

from app import auth, jobs


@pytest.fixture
def fake_jobs(monkeypatch: pytest.MonkeyPatch) -> List[jobs.Job]:
    """Enable jobs but replace the subprocess with an instant, recorded run."""
    ran: List[jobs.Job] = []

    def fake_run(self: jobs.JobManager, job: jobs.Job, env: Dict[str, str]) -> None:
        job.status, job.exit_code, job.meaning = "succeeded", 0, "ok"
        job.output = f"ran {' '.join(job.command)} key={'FRAMEWORK_API_KEY' in env}"
        ran.append(job)

    monkeypatch.setenv("JOBS_ENABLED", "true")
    monkeypatch.setattr(jobs.JobManager, "_run", fake_run)
    monkeypatch.setattr(jobs, "manager", jobs.JobManager())
    return ran


def test_config_is_public_and_describes_server(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTH_ENABLED", "true")
    body = client.get("/api/config").json()
    assert body["auth_enabled"] is True
    assert body["jobs_enabled"] is False  # off unless explicitly enabled
    assert body["policy"]["LOW"] == ["unit_tests", "configuration_validation"]
    assert body["exit_codes"]["deploy"]["3"] == "refused by the deployment gate"


def test_whoami(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/whoami").json()["role"] == "admin"  # development profile
    monkeypatch.setenv("AUTH_ENABLED", "true")
    key = auth.create_key("bob", "approver", actor="test")
    me = client.get("/api/whoami", headers={"X-API-Key": key}).json()
    assert (me["name"], me["role"]) == ("bob", "approver")
    assert client.get("/api/whoami").status_code == 401


def test_risk_preview_matches_engine(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTH_ENABLED", "true")  # preview is public: no data involved
    body = client.get(
        "/api/risk/preview",
        params={"impact": 92, "complexity": 56, "criticality": 79, "history": 27},
    ).json()
    assert (body["risk_score"], body["risk_level"]) == (70.0, "HIGH")
    assert body["policy"]["manual_approval_required"] is True


@pytest.mark.parametrize(
    "params", [{"impact": 101, "complexity": 1, "criticality": 1, "history": 1}, {"impact": 1}]
)
def test_risk_preview_validation(client: TestClient, params: dict) -> None:
    assert client.get("/api/risk/preview", params=params).status_code == 422


def test_target_status_when_down(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> None:
    import os

    monkeypatch.setenv("SAMPLE_APP_URL", "http://127.0.0.1:9")
    with open(os.environ["VERSION_HISTORY_FILE"], "w", encoding="utf-8") as f:
        f.write(
            "2026-12-21T00:00:00\tdeploy\tv1->v2\tSUCCESS\n"
            "2026-12-21T00:01:00\trollback\tv2->v1\tSUCCESS\n"
        )
    body = client.get("/api/target").json()
    assert body["reachable"] is False
    assert body["deployed_version"] == "v1"
    assert [h["action"] for h in body["history"]] == ["rollback", "deploy"]


def test_jobs_disabled_by_default(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post("/api/jobs", json={"kind": "validate", "change_id": cid})
    assert res.status_code == 403
    assert "JOBS_ENABLED" in res.json()["detail"]


def test_submit_validate_job(client: TestClient, make_change, fake_jobs: list) -> None:
    cid = make_change("MEDIUM")["change_id"]
    res = client.post(
        "/api/jobs",
        json={
            "kind": "validate",
            "change_id": cid,
            "mode": "conventional",
            "inject_failure": ["integration_tests"],
        },
    )
    assert res.status_code == 202
    job_id = res.json()["id"]
    jobs.manager.wait_idle()
    job = client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "succeeded"
    assert job["command"][:3] == ["scripts/validate.py", "--change-id", str(cid)]
    assert job["command"][3:5] == ["--mode", "conventional"]
    assert job["command"][-2:] == ["--inject-failure", "integration_tests"]
    listed = client.get("/api/jobs", params={"change_id": cid}).json()
    assert [j["id"] for j in listed] == [job_id]
    assert "output" not in listed[0]
    events = client.get(f"/api/changes/{cid}/audit").json()
    assert events[-1]["event"] == "JOB_SUBMITTED"
    assert json.loads(events[-1]["details"])["kind"] == "validate"


def test_deploy_job_with_fault_and_force(client: TestClient, make_change, fake_jobs: list) -> None:
    cid = make_change("HIGH")["change_id"]
    res = client.post(
        "/api/jobs",
        json={
            "kind": "deploy",
            "change_id": cid,
            "version": "v7",
            "fault": "crash",
            "force": True,
            "reason": "testing the override path",
        },
    )
    assert res.status_code == 202
    command = res.json()["command"]
    assert command[command.index("--version") + 1] == "v7-fault-crash"
    assert command[-3:] == ["--force", "--reason", "testing the override path"]
    assert sys.executable not in command  # the interpreter is not exposed


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "validate"},
        {"kind": "deploy", "change_id": 1},
        {"kind": "deploy", "change_id": 1, "version": "../etc"},
        {"kind": "deploy", "change_id": 1, "version": "v2; rm -rf /"},
        {"kind": "rollback", "fault": "crash"},
        {"kind": "deploy", "version": "v2", "inject_failure": ["unit_tests"]},
        {"kind": "deploy", "version": "v2", "force": True, "reason": "long enough reason"},
        {"kind": "validate", "change_id": 1, "inject_failure": ["rm"]},
        {"kind": "shell", "change_id": 1},
        {"kind": "deploy", "version": "v2", "adapter": "iis"},
    ],
)
def test_job_request_validation(
    client: TestClient, make_change, fake_jobs: list, body: dict
) -> None:
    make_change("LOW")
    assert client.post("/api/jobs", json=body).status_code == 422


def test_job_for_missing_change_404(client: TestClient, fake_jobs: list) -> None:
    assert client.post("/api/jobs", json={"kind": "validate", "change_id": 99}).status_code == 404
    assert client.get("/api/jobs/12345").status_code == 404


def test_job_roles(
    client: TestClient, make_change, fake_jobs: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    cid = make_change("HIGH")["change_id"]
    monkeypatch.setenv("AUTH_ENABLED", "true")
    submitter = auth.create_key("sam", "submitter", actor="test")
    approver = auth.create_key("ann", "approver", actor="test")
    deploy = {"kind": "deploy", "change_id": cid, "version": "v3"}
    assert client.post("/api/jobs", json=deploy, headers={"X-API-Key": approver}).status_code == 403
    ok = client.post("/api/jobs", json=deploy, headers={"X-API-Key": submitter})
    assert ok.status_code == 202 and ok.json()["actor"] == "sam"
    forced = {**deploy, "force": True, "reason": "submitters may not force"}
    assert (
        client.post("/api/jobs", json=forced, headers={"X-API-Key": submitter}).status_code == 403
    )
    jobs.manager.wait_idle()
    assert "key=True" in jobs.manager.get(ok.json()["id"]).output  # runs as the caller


def test_build_command_never_uses_a_shell_string() -> None:
    cmd = jobs.build_command("rollback", {"adapter": "artifact"}, "http://api")
    assert cmd[1:] == [
        "scripts/deploy.py",
        "rollback",
        "--url",
        jobs.sample_app_url(),
        "--adapter",
        "artifact",
    ]
    with pytest.raises(ValueError):
        jobs.build_command("format-disk", {}, "http://api")

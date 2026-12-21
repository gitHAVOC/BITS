"""Pipeline run recording with typed statuses."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

GOOD = {
    "build_status": "SUCCESS",
    "approval_status": "NOT_REQUIRED",
    "deployment_status": "SUCCESS",
    "verification_status": "PASSED",
    "rollback_status": "NOT_REQUIRED",
    "details": "Automated test run",
}


def test_record_and_list_pipeline_runs(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    first = client.post(f"/api/changes/{cid}/pipeline-runs", json=GOOD)
    assert first.status_code == 201
    second = client.post(
        f"/api/changes/{cid}/pipeline-runs",
        json={
            **GOOD,
            "build_status": "FAILED",
            "deployment_status": "FAILED",
            "verification_status": "FAILED",
            "rollback_status": "SUCCESS",
        },
    )
    history = client.get(f"/api/changes/{cid}/pipeline-runs").json()
    assert [h["id"] for h in history] == [
        second.json()["pipeline_run_id"],
        first.json()["pipeline_run_id"],
    ]
    assert history[0]["rollback_status"] == "SUCCESS"
    assert history[1]["details"] == "Automated test run"


def test_pipeline_defaults(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    client.post(f"/api/changes/{cid}/pipeline-runs", json={"build_status": "SUCCESS"})
    run = client.get(f"/api/changes/{cid}/pipeline-runs").json()[0]
    assert run["approval_status"] == "NOT_REQUIRED"
    assert run["deployment_status"] == "NOT_STARTED"
    assert run["verification_status"] == "NOT_STARTED"
    assert run["rollback_status"] == "NOT_REQUIRED"


@pytest.mark.parametrize(
    "override",
    [
        {"build_status": "anything-goes"},
        {"approval_status": "MAYBE"},
        {"deployment_status": "DONE"},
        {"verification_status": "OK"},
        {"rollback_status": "YES"},
    ],
)
def test_unknown_pipeline_status_422(client: TestClient, make_change, override: dict) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post(f"/api/changes/{cid}/pipeline-runs", json={**GOOD, **override})
    assert res.status_code == 422


def test_pipeline_for_missing_change_404(client: TestClient) -> None:
    assert client.post("/api/changes/999/pipeline-runs", json=GOOD).status_code == 404

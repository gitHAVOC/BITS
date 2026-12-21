"""Validation results and their audit trail."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_api_record_validation_and_audit(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post(
        f"/api/changes/{cid}/validation-runs",
        json={"check_name": "unit_tests", "status": "PASSED", "evidence": "7 passed in 0.42s"},
    )
    assert res.status_code == 201
    assert res.json() == {"recorded": True, "status": "PASSED"}
    events = [item["event"] for item in client.get(f"/api/changes/{cid}/audit").json()]
    assert "CHANGE_CREATED" in events
    assert "VALIDATION_RECORDED" in events


def test_status_is_case_insensitive(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post(
        f"/api/changes/{cid}/validation-runs", json={"check_name": "unit_tests", "status": "failed"}
    )
    assert res.json()["status"] == "FAILED"


def test_invalid_validation_status_400(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post(
        f"/api/changes/{cid}/validation-runs", json={"check_name": "unit_tests", "status": "BOGUS"}
    )
    assert res.status_code == 400
    assert res.json()["detail"] == "Invalid validation status"


def test_unknown_check_name_422(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    res = client.post(
        f"/api/changes/{cid}/validation-runs", json={"check_name": "whatever", "status": "PASSED"}
    )
    assert res.status_code == 422


def test_check_outside_policy_422(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post(
        f"/api/changes/{cid}/validation-runs",
        json={"check_name": "integration_tests", "status": "PASSED"},
    )
    assert res.status_code == 422
    assert "not part of the LOW policy" in res.json()["detail"]


def test_validation_for_missing_change_404(client: TestClient) -> None:
    res = client.post(
        "/api/changes/999/validation-runs", json={"check_name": "unit_tests", "status": "PASSED"}
    )
    assert res.status_code == 404


@pytest.mark.parametrize("payload", [{}, {"check_name": "unit_tests"}, {"status": "PASSED"}])
def test_validation_payload_422(client: TestClient, make_change, payload: dict) -> None:
    cid = make_change("LOW")["change_id"]
    assert client.post(f"/api/changes/{cid}/validation-runs", json=payload).status_code == 422


def test_validation_history_newest_first(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    for check, status in [
        ("unit_tests", "PASSED"),
        ("integration_tests", "FAILED"),
        ("integration_tests", "PASSED"),
    ]:
        client.post(
            f"/api/changes/{cid}/validation-runs", json={"check_name": check, "status": status}
        )
    history = client.get(f"/api/changes/{cid}/validation-runs").json()
    assert [(h["check_name"], h["status"]) for h in history] == [
        ("integration_tests", "PASSED"),
        ("integration_tests", "FAILED"),
        ("unit_tests", "PASSED"),
    ]
    assert [h["id"] for h in history] == sorted((h["id"] for h in history), reverse=True)

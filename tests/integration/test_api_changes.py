"""Change registration, retrieval, reassessment."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient


def test_api_health(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "UP"


def test_root_points_to_docs(client: TestClient) -> None:
    assert client.get("/").json()["documentation"] == "/docs"


def test_api_create_and_fetch_change(client: TestClient) -> None:
    payload = {
        "title": "Update checkout service",
        "description": "Modify payment gateway timeout settings",
        "impact": 80,
        "complexity": 75,
        "criticality": 85,
        "history": 60,
    }
    res = client.post("/api/changes", json=payload)
    assert res.status_code == 201
    data = res.json()
    assert data["risk_level"] == "HIGH"
    assert set(data) == {"change_id", "risk_score", "risk_level", "policy"}
    fetch = client.get(f"/api/changes/{data['change_id']}")
    assert fetch.status_code == 200
    assert fetch.json()["title"] == payload["title"]


@pytest.mark.parametrize(("tier", "score"), [("LOW", 20.0), ("MEDIUM", 52.0), ("HIGH", 93.0)])
def test_documented_samples_through_api(make_change, tier: str, score: float) -> None:
    data = make_change(tier)
    assert data["risk_score"] == score
    assert data["risk_level"] == tier


def test_boundary_vector_is_high_through_api(make_change) -> None:
    data = make_change("LOW", impact=92, complexity=56, criticality=79, history=27)
    assert (data["risk_score"], data["risk_level"]) == (70.0, "HIGH")


def test_api_change_not_found(client: TestClient) -> None:
    res = client.get("/api/changes/999999")
    assert res.status_code == 404
    assert res.json()["detail"] == "Change not found"


@pytest.mark.parametrize("path", ["policy", "validation-runs", "pipeline-runs", "audit"])
def test_subresources_404(client: TestClient, path: str) -> None:
    assert client.get(f"/api/changes/424242/{path}").status_code == 404


def test_list_changes_newest_first(client: TestClient, make_change) -> None:
    ids = [make_change("LOW", title=f"Change {i}")["change_id"] for i in range(3)]
    listed = [row["id"] for row in client.get("/api/changes").json()]
    assert listed == sorted(ids, reverse=True)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {
            "title": "ab",
            "description": "valid desc",
            "impact": 1,
            "complexity": 1,
            "criticality": 1,
            "history": 1,
        },
        {
            "title": "valid",
            "description": "bad",
            "impact": 1,
            "complexity": 1,
            "criticality": 1,
            "history": 1,
        },
        {
            "title": "valid",
            "description": "valid desc",
            "impact": 101,
            "complexity": 1,
            "criticality": 1,
            "history": 1,
        },
        {
            "title": "valid",
            "description": "valid desc",
            "impact": -1,
            "complexity": 1,
            "criticality": 1,
            "history": 1,
        },
        {
            "title": "valid",
            "description": "valid desc",
            "impact": 50.5,
            "complexity": 1,
            "criticality": 1,
            "history": 1,
        },
        {
            "title": "valid",
            "description": "valid desc",
            "impact": "50",
            "complexity": 1,
            "criticality": 1,
            "history": 1,
        },
    ],
)
def test_invalid_change_payloads_422(client: TestClient, payload: dict) -> None:
    assert client.post("/api/changes", json=payload).status_code == 422


def test_policy_endpoint(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    policy = client.get(f"/api/changes/{cid}/policy").json()
    assert policy["risk_level"] == "HIGH"
    assert policy["manual_approval_required"] is True


def test_reassess_without_body_keeps_values(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    res = client.post(f"/api/changes/{cid}/reassess")
    assert res.status_code == 200
    assert (res.json()["risk_score"], res.json()["risk_level"]) == (52.0, "MEDIUM")


def test_reassess_with_updated_factors(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post(f"/api/changes/{cid}/reassess", json={"impact": 80})
    assert res.status_code == 200
    body = res.json()
    assert (body["risk_score"], body["risk_level"]) == (41.0, "MEDIUM")
    stored = client.get(f"/api/changes/{cid}").json()
    assert stored["impact"] == 80
    assert stored["complexity"] == 20
    assert stored["risk_level"] == "MEDIUM"
    events = client.get(f"/api/changes/{cid}/audit").json()
    assert events[-1]["event"] == "RISK_REASSESSED"
    assert json.loads(events[-1]["details"])["old_level"] == "LOW"


def test_reassess_404(client: TestClient) -> None:
    assert client.post("/api/changes/999/reassess", json={"impact": 10}).status_code == 404


@pytest.mark.parametrize("body", [{"impact": 101}, {"history": -5}, {"complexity": "x"}])
def test_reassess_validation_errors(client: TestClient, make_change, body: dict) -> None:
    cid = make_change("LOW")["change_id"]
    assert client.post(f"/api/changes/{cid}/reassess", json=body).status_code == 422

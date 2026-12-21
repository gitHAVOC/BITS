"""Read-only endpoints the dashboard uses: pagination, filters, breakdown, rollback counts."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def seeded(client: TestClient, make_change) -> list:
    ids = []
    for i, tier in enumerate(["LOW", "MEDIUM", "HIGH", "LOW", "MEDIUM", "LOW"]):
        ids.append(make_change(tier, title=f"Change {i}")["change_id"])
    return ids


def test_list_without_params_is_unchanged(client: TestClient, seeded: list) -> None:
    body = client.get("/api/changes").json()
    assert isinstance(body, list)
    assert [c["id"] for c in body] == sorted(seeded, reverse=True)
    assert "gate" not in body[0]


def test_filter_only_keeps_list_shape(client: TestClient, seeded: list) -> None:
    body = client.get("/api/changes", params={"risk_level": "LOW"}).json()
    assert isinstance(body, list)
    assert {c["risk_level"] for c in body} == {"LOW"}
    assert len(body) == 3


def test_pagination_envelope(client: TestClient, seeded: list) -> None:
    first = client.get("/api/changes", params={"page": 1, "page_size": 4}).json()
    second = client.get("/api/changes", params={"page": 2, "page_size": 4}).json()
    assert (first["total"], first["pages"], first["page_size"]) == (6, 2, 4)
    assert len(first["items"]) == 4 and len(second["items"]) == 2
    ids = [c["id"] for c in first["items"] + second["items"]]
    assert ids == sorted(seeded, reverse=True)
    item = first["items"][0]
    assert item["gate"]["allowed"] is False
    assert item["breakdown"]["risk_score"] == item["risk_score"]


def test_pagination_with_filter_and_sort(client: TestClient, seeded: list) -> None:
    body = client.get(
        "/api/changes",
        params={"risk_level": "MEDIUM", "page_size": 10, "sort": "risk_score", "order": "asc"},
    ).json()
    assert body["total"] == 2
    assert [c["risk_level"] for c in body["items"]] == ["MEDIUM", "MEDIUM"]


@pytest.mark.parametrize(
    "params",
    [
        {"page": 0},
        {"page_size": 101},
        {"risk_level": "CRITICAL"},
        {"sort": "evil; DROP"},
        {"order": "sideways"},
    ],
)
def test_list_param_validation(client: TestClient, params: dict) -> None:
    assert client.get("/api/changes", params=params).status_code == 422


def test_breakdown_endpoint(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    body = client.get(f"/api/changes/{cid}/breakdown").json()
    assert body["contributions"] == {
        "impact": 21.0,
        "complexity": 12.5,
        "criticality": 12.5,
        "history": 6.0,
    }
    assert body["thresholds"] == {"HIGH": 70, "MEDIUM": 40}
    assert client.get("/api/changes/999/breakdown").status_code == 404


def test_summary_rollback_counts(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    for rollback in ("SUCCESS", "SUCCESS", "FAILED", "NOT_REQUIRED"):
        client.post(
            f"/api/changes/{cid}/pipeline-runs",
            json={"build_status": "FAILED", "rollback_status": rollback},
        )
    assert client.get("/api/reports/summary").json()["rollback_results"] == {
        "SUCCESS": 2,
        "FAILED": 1,
    }


def test_root_links_dashboard(client: TestClient) -> None:
    assert client.get("/").json()["dashboard"] == "/dashboard"

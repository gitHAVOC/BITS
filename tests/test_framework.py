import os
import tempfile
import pytest
from fastapi.testclient import TestClient

# Configure an isolated temporary SQLite database before importing app
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DB_PATH"] = _tmp_db.name

from app.main import app, calculate_risk, get_policy, initialize_db  # noqa: E402


@pytest.fixture(autouse=True)
def setup_test_db():
    initialize_db()
    yield


client = TestClient(app)


# --- Unit Tests: Risk Scoring & Policy Mapping ---

def test_low_risk():
    score, level = calculate_risk(10, 10, 10, 10)
    assert score == 10.0
    assert level == "LOW"


def test_medium_risk():
    score, level = calculate_risk(50, 50, 50, 50)
    assert score == 50.0
    assert level == "MEDIUM"


def test_high_risk():
    score, level = calculate_risk(90, 90, 90, 90)
    assert score == 90.0
    assert level == "HIGH"


def test_maximum_risk():
    score, level = calculate_risk(100, 100, 100, 100)
    assert score == 100.0
    assert level == "HIGH"


def test_low_policy():
    policy = get_policy("LOW")
    assert "unit_tests" in policy["required_checks"]
    assert "integration_tests" not in policy["required_checks"]
    assert policy["manual_approval_required"] is False


def test_medium_policy():
    policy = get_policy("MEDIUM")
    assert "integration_tests" in policy["required_checks"]
    assert policy["manual_approval_required"] is False


def test_high_policy():
    policy = get_policy("HIGH")
    assert "manual_approval" in policy["required_checks"]
    assert policy["manual_approval_required"] is True


# --- API Integration Tests ---

def test_api_health():
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "UP"


def test_api_create_and_fetch_change():
    payload = {
        "title": "Update checkout service",
        "description": "Modify payment gateway timeout settings",
        "impact": 80,
        "complexity": 75,
        "criticality": 85,
        "history": 60
    }
    res = client.post("/api/changes", json=payload)
    assert res.status_code == 201
    data = res.json()
    assert data["risk_level"] == "HIGH"
    change_id = data["change_id"]

    fetch = client.get(f"/api/changes/{change_id}")
    assert fetch.status_code == 200
    assert fetch.json()["title"] == payload["title"]


def test_api_change_not_found():
    res = client.get("/api/changes/999999")
    assert res.status_code == 404


def test_api_record_validation_and_audit():
    create_res = client.post("/api/changes", json={
        "title": "Minor CSS adjustment",
        "description": "Fix button padding on home page",
        "impact": 15,
        "complexity": 10,
        "criticality": 15,
        "history": 10
    })
    cid = create_res.json()["change_id"]

    val_res = client.post(f"/api/changes/{cid}/validation-runs", json={
        "check_name": "unit_tests",
        "status": "PASSED",
        "evidence": "7 passed in 0.42s"
    })
    assert val_res.status_code == 201

    audit_res = client.get(f"/api/changes/{cid}/audit")
    assert audit_res.status_code == 200
    events = [item["event"] for item in audit_res.json()]
    assert "CHANGE_CREATED" in events
    assert "VALIDATION_RECORDED" in events


def test_api_pipeline_and_reports():
    create_res = client.post("/api/changes", json={
        "title": "Database index update",
        "description": "Add index on orders table",
        "impact": 55,
        "complexity": 50,
        "criticality": 60,
        "history": 40
    })
    cid = create_res.json()["change_id"]

    pipe_res = client.post(f"/api/changes/{cid}/pipeline-runs", json={
        "build_status": "SUCCESS",
        "approval_status": "NOT_REQUIRED",
        "deployment_status": "SUCCESS",
        "verification_status": "PASSED",
        "rollback_status": "NOT_REQUIRED",
        "details": "Automated test run"
    })
    assert pipe_res.status_code == 201

    summary = client.get("/api/reports/summary")
    assert summary.status_code == 200
    assert summary.json()["total_changes"] >= 1

    csv_res = client.get("/api/reports/export")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]

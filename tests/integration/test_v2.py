import pytest

from app import auth
from app.settings import DEFAULT

pytestmark = pytest.mark.integration
CHANGE = {
    "title": "Schema migration",
    "description": "Create order table",
    "impact": 20,
    "complexity": 20,
    "criticality": 20,
    "history": 20,
    "change_type": "Database",
}


def test_versioned_rules(client, monkeypatch):
    assert client.post("/api/settings", json=DEFAULT).status_code == 403
    old = client.post("/api/changes", json=CHANGE).json()
    assert "integration_tests" in old["policy"]["required_checks"]
    monkeypatch.setenv("AUTH_ENABLED", "true")
    client.headers["X-API-Key"] = auth.create_key("owner", "admin", actor="test")
    assert client.post("/api/settings", json={**DEFAULT, "weights": {}}).status_code == 422
    new = {**DEFAULT, "thresholds": {"MEDIUM": 10, "HIGH": 20}}
    assert client.post("/api/settings", json=new).json()["revision"] == 1
    assert client.get("/api/settings").json()["history"][0]["config"] == new
    assert client.post("/api/changes", json=CHANGE).json()["risk_level"] == "HIGH"
    gate = client.get(f"/api/changes/{old['change_id']}/gate").json()
    assert gate["risk_level"] == "LOW" and "integration_tests" in gate["missing"]
    assert client.post("/api/settings", json=DEFAULT).status_code == 200


def test_quote_and_store():
    from fastapi.testclient import TestClient

    from sample_app.main import app

    with TestClient(app) as store:
        assert store.get("/quote?quantity=2").json()["paise"] == 25000
        assert store.get("/quote?quantity=0").status_code == 422
        assert "Order calculator" in store.get("/store").text


def test_rules_match_preview_and_gate(client):
    params = {
        k: CHANGE[k] for k in ("impact", "complexity", "criticality", "history", "change_type")
    }
    preview = client.get("/api/risk/preview", params=params).json()
    created = client.post("/api/changes", json=CHANGE).json()
    assert preview["policy"] == created["policy"]
    cid = created["change_id"]
    assert client.get(f"/api/changes/{cid}").json()["environment"] == "Staging"
    assert client.get("/api/reports/pipelines").json() == []
    for check in ["unit_tests", "configuration_validation", "integration_tests"]:
        assert not client.get(f"/api/changes/{cid}/gate").json()["allowed"]
        client.post(
            f"/api/changes/{cid}/validation-runs", json={"check_name": check, "status": "PASSED"}
        )
    assert client.get(f"/api/changes/{cid}/gate").json()["allowed"]

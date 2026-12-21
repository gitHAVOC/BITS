"""Summary aggregation, CSV export and audit ordering."""

from __future__ import annotations

import csv
import io

from fastapi.testclient import TestClient


def _validate(client: TestClient, cid: int, check: str, status: str) -> None:
    res = client.post(
        f"/api/changes/{cid}/validation-runs", json={"check_name": check, "status": status}
    )
    assert res.status_code == 201


def test_summary_aggregation(client: TestClient, make_change) -> None:
    low = make_change("LOW")["change_id"]
    medium = make_change("MEDIUM")["change_id"]
    make_change("MEDIUM")
    make_change("HIGH")
    _validate(client, low, "unit_tests", "PASSED")
    _validate(client, medium, "unit_tests", "PASSED")
    _validate(client, medium, "integration_tests", "FAILED")
    client.post(
        f"/api/changes/{medium}/pipeline-runs",
        json={"build_status": "SUCCESS", "verification_status": "PASSED"},
    )
    client.post(
        f"/api/changes/{low}/pipeline-runs",
        json={"build_status": "FAILED", "verification_status": "FAILED"},
    )
    summary = client.get("/api/reports/summary").json()
    assert summary["total_changes"] == 4
    assert summary["risk_distribution"] == {"LOW": 1, "MEDIUM": 2, "HIGH": 1}
    assert summary["validation_results"] == {"PASSED": 2, "FAILED": 1}
    assert summary["deployment_verification"] == {"PASSED": 1, "FAILED": 1}


def test_empty_summary(client: TestClient) -> None:
    assert client.get("/api/reports/summary").json() == {
        "total_changes": 0,
        "risk_distribution": {},
        "validation_results": {},
        "deployment_verification": {},
    }


def test_csv_export_content(client: TestClient, make_change) -> None:
    make_change("LOW", title="First change")
    make_change("HIGH", title="Second, with comma")
    res = client.get("/api/reports/export")
    assert res.status_code == 200
    assert "text/csv" in res.headers["content-type"]
    assert "change-report.csv" in res.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(res.text)))
    assert rows[0] == ["ID", "Title", "Risk Score", "Risk Level", "Created At"]
    assert rows[1][1:4] == ["First change", "20.0", "LOW"]
    assert rows[2][1:4] == ["Second, with comma", "93.0", "HIGH"]
    assert len(rows) == 3


def test_audit_chronological(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    _validate(client, cid, "unit_tests", "PASSED")
    client.post(f"/api/changes/{cid}/reassess")
    client.post(f"/api/changes/{cid}/pipeline-runs", json={"build_status": "SUCCESS"})
    events = client.get(f"/api/changes/{cid}/audit").json()
    assert [e["event"] for e in events] == [
        "CHANGE_CREATED",
        "VALIDATION_RECORDED",
        "RISK_REASSESSED",
        "PIPELINE_RECORDED",
    ]
    assert [e["id"] for e in events] == sorted(e["id"] for e in events)

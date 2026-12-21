"""Summary aggregation, CSV export and audit ordering."""

from __future__ import annotations

import csv
import io

import pytest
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
        "rollback_results": {},
        "validation_runs_by_tier": {},
        "avg_validation_ms_by_tier": {},
        "avg_checks_executed_by_tier": {},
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


def test_summary_validation_averages(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    for run_id, durations in (("run-a", (100, 300)), ("run-b", (200, 400))):
        for check, ms in zip(("unit_tests", "integration_tests"), durations):
            client.post(
                f"/api/changes/{cid}/validation-runs",
                json={
                    "check_name": check,
                    "status": "PASSED",
                    "duration_ms": ms,
                    "mode": "risk-based",
                    "run_id": run_id,
                },
            )
    summary = client.get("/api/reports/summary").json()
    assert summary["validation_runs_by_tier"] == {"MEDIUM": 2}
    assert summary["avg_validation_ms_by_tier"] == {"MEDIUM": 500.0}
    assert summary["avg_checks_executed_by_tier"] == {"MEDIUM": 2.0}


def experiment_payload(cid: int, experiment: str, **overrides: object) -> dict:
    payload = {
        "experiment": experiment,
        "run_label": "lbl",
        "change_id": cid,
        "started_at": "2026-12-21T00:00:00+00:00",
        "finished_at": "2026-12-21T00:00:01+00:00",
        "checks_planned": 6,
        "checks_executed": 5,
        "validation_ms": 1000,
        "validation_outcome": "PASSED",
        "deploy_attempted": True,
        "deploy_succeeded": True,
    }
    payload.update(overrides)
    return payload


def test_experiment_runs_and_report(client: TestClient, make_change) -> None:
    low = make_change("LOW")["change_id"]
    high = make_change("HIGH")["change_id"]
    posts = [
        experiment_payload(low, "A", validation_ms=1000),
        experiment_payload(
            high,
            "A",
            validation_ms=3000,
            injected_defect="integration_tests",
            defect_detected=True,
            validation_outcome="FAILED",
            deploy_attempted=False,
            deploy_succeeded=False,
        ),
        experiment_payload(
            low,
            "C",
            validation_ms=400,
            checks_executed=2,
            verification_failed=True,
            rollback_attempted=True,
            rollback_succeeded=True,
            deploy_succeeded=False,
            injected_fault="crash",
            service_healthy_after=True,
        ),
        experiment_payload(
            high, "C", validation_ms=2600, injected_defect="unit_tests", defect_detected=False
        ),
    ]
    for payload in posts:
        assert client.post("/api/experiment-runs", json=payload).status_code == 201
    raw = client.get("/api/experiment-runs", params={"experiment": "C"}).json()
    assert [r["risk_level"] for r in raw] == ["LOW", "HIGH"]
    report = client.get("/api/reports/experiments", params={"run_label": "lbl"}).json()
    a, c = report["experiments"]["A"]["overall"], report["experiments"]["C"]["overall"]
    assert report["total_runs"] == 4
    assert a["avg_validation_ms"] == 2000.0
    assert a["failed_changes_detected"] == 1
    assert a["deploy_attempts"] == 1
    assert a["deployment_success_rate_pct"] == 100.0
    assert a["detection_rate_pct"] == 100.0
    assert c["deployment_success_rate_pct"] == 50.0
    assert c["verification_failures"] == 1
    assert c["rollback_attempts"] == 1
    assert c["defects_missed"] == 1
    assert c["detection_rate_pct"] == 0.0
    assert report["experiments"]["C"]["by_tier"]["LOW"]["avg_checks_executed"] == 2.0
    events = [e["event"] for e in client.get(f"/api/changes/{low}/audit").json()]
    assert "EXPERIMENT_RUN_RECORDED" in events


@pytest.mark.parametrize(
    "override",
    [
        {"experiment": "D"},
        {"validation_outcome": "MAYBE"},
        {"checks_executed": -1},
        {"injected_defect": "nope"},
    ],
)
def test_experiment_run_validation(client: TestClient, make_change, override: dict) -> None:
    cid = make_change("LOW")["change_id"]
    res = client.post("/api/experiment-runs", json={**experiment_payload(cid, "A"), **override})
    assert res.status_code == 422


def test_experiment_run_missing_change_404(client: TestClient) -> None:
    assert client.post("/api/experiment-runs", json=experiment_payload(999, "A")).status_code == 404

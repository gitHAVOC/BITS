"""Deployment gate, approvals, reassessment invalidation, overrides."""

from __future__ import annotations

import json
from typing import Dict, Iterable, Optional

import pytest
from fastapi.testclient import TestClient

from app.risk import required_checks

RUNNABLE = {
    tier: [c for c in required_checks(tier) if c != "manual_approval"]
    for tier in ("LOW", "MEDIUM", "HIGH")
}


def record(client: TestClient, cid: int, results: Dict[str, str]) -> None:
    for check, status in results.items():
        res = client.post(
            f"/api/changes/{cid}/validation-runs", json={"check_name": check, "status": status}
        )
        assert res.status_code == 201, res.text


def approve(
    client: TestClient,
    cid: int,
    decision: str = "APPROVED",
    justification: Optional[str] = "looks good",
) -> dict:
    res = client.post(
        f"/api/changes/{cid}/approvals",
        json={"approver": "alice", "decision": decision, "justification": justification},
    )
    assert res.status_code == 201, res.text
    return res.json()


def gate(client: TestClient, cid: int) -> dict:
    res = client.get(f"/api/changes/{cid}/gate")
    assert res.status_code == 200
    return res.json()


def all_passed(tier: str, except_: Iterable[str] = ()) -> Dict[str, str]:
    return {c: "PASSED" for c in RUNNABLE[tier] if c not in except_}


# --- Gate matrix -----------------------------------------------------------


@pytest.mark.parametrize("tier", ["LOW", "MEDIUM"])
def test_low_medium_allowed_when_all_checks_pass(
    client: TestClient, make_change, tier: str
) -> None:
    cid = make_change(tier)["change_id"]
    record(client, cid, all_passed(tier))
    result = gate(client, cid)
    assert result["allowed"] is True
    assert result["passed"] == RUNNABLE[tier]
    assert result["failed"] == result["missing"] == []
    assert result["approval_required"] is False


@pytest.mark.parametrize("tier", ["LOW", "MEDIUM", "HIGH"])
def test_denied_with_no_results(client: TestClient, make_change, tier: str) -> None:
    cid = make_change(tier)["change_id"]
    result = gate(client, cid)
    assert result["allowed"] is False
    assert result["missing"] == RUNNABLE[tier]
    assert result["required"] == required_checks(tier)


@pytest.mark.parametrize("tier", ["LOW", "MEDIUM", "HIGH"])
def test_denied_when_one_check_failed(client: TestClient, make_change, tier: str) -> None:
    cid = make_change(tier)["change_id"]
    failing = RUNNABLE[tier][-1]
    record(client, cid, {**all_passed(tier), failing: "FAILED"})
    if tier == "HIGH":
        approve(client, cid)
    result = gate(client, cid)
    assert result["allowed"] is False
    assert result["failed"] == [failing]
    assert f"check {failing} failed" in result["reasons"]


@pytest.mark.parametrize("tier", ["LOW", "MEDIUM", "HIGH"])
def test_skipped_counts_as_missing(client: TestClient, make_change, tier: str) -> None:
    cid = make_change(tier)["change_id"]
    record(client, cid, {**all_passed(tier), "unit_tests": "SKIPPED"})
    assert gate(client, cid)["missing"] == ["unit_tests"]


def test_high_needs_approval(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    record(client, cid, all_passed("HIGH"))
    denied = gate(client, cid)
    assert denied["allowed"] is False
    assert denied["reasons"] == ["HIGH risk change has no approval"]
    approval = approve(client, cid)
    allowed = gate(client, cid)
    assert allowed["allowed"] is True
    assert allowed["approval"]["id"] == approval["id"]
    assert allowed["approval"]["approver"] == "alice"


def test_high_rejected_approval_denies(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    record(client, cid, all_passed("HIGH"))
    approve(client, cid, "APPROVED")
    approve(client, cid, "REJECTED", "rollback plan missing")
    result = gate(client, cid)
    assert result["allowed"] is False
    assert result["reasons"] == ["latest approval is REJECTED"]


def test_latest_result_wins(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    record(client, cid, {"unit_tests": "PASSED", "configuration_validation": "PASSED"})
    record(client, cid, {"unit_tests": "FAILED"})
    assert gate(client, cid)["failed"] == ["unit_tests"]
    record(client, cid, {"unit_tests": "PASSED"})
    assert gate(client, cid)["allowed"] is True


def test_gate_404(client: TestClient) -> None:
    assert client.get("/api/changes/999/gate").status_code == 404


# --- Approvals -------------------------------------------------------------


def test_rejection_requires_justification(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    for justification in (None, "", "   "):
        res = client.post(
            f"/api/changes/{cid}/approvals",
            json={"approver": "bob", "decision": "REJECTED", "justification": justification},
        )
        assert res.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [{"approver": "bob", "decision": "MAYBE"}, {"decision": "APPROVED"}, {"approver": "bob"}],
)
def test_invalid_approval_payload(client: TestClient, make_change, payload: dict) -> None:
    cid = make_change("HIGH")["change_id"]
    assert client.post(f"/api/changes/{cid}/approvals", json=payload).status_code == 422


def test_approval_history_and_audit(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    first = approve(client, cid, "REJECTED", "needs load test")
    second = approve(client, cid, "APPROVED", "load test done")
    history = client.get(f"/api/changes/{cid}/approvals").json()
    assert [a["id"] for a in history] == [second["id"], first["id"]]
    assert history[1]["justification"] == "needs load test"
    assert history[0]["created_at"]
    events = [e["event"] for e in client.get(f"/api/changes/{cid}/audit").json()]
    assert events[-2:] == ["APPROVAL_REJECTED", "APPROVAL_APPROVED"]


def test_approval_404(client: TestClient) -> None:
    res = client.post("/api/changes/999/approvals", json={"approver": "a", "decision": "APPROVED"})
    assert res.status_code == 404
    assert client.get("/api/changes/999/approvals").status_code == 404


# --- Reassessment ----------------------------------------------------------


def test_raise_tier_invalidates_added_checks_only(client: TestClient, make_change) -> None:
    # Start MEDIUM, pass everything, drop to LOW, then raise back to MEDIUM.
    cid = make_change("MEDIUM")["change_id"]
    record(client, cid, all_passed("MEDIUM"))
    client.post(f"/api/changes/{cid}/reassess", json={"impact": 0, "complexity": 0})
    assert gate(client, cid)["risk_level"] == "LOW"
    assert gate(client, cid)["allowed"] is True
    raised = client.post(f"/api/changes/{cid}/reassess", json={"impact": 60, "complexity": 50})
    assert raised.json()["invalidated_checks"] == ["dependency_validation", "integration_tests"]
    result = gate(client, cid)
    assert result["risk_level"] == "MEDIUM"
    assert result["passed"] == ["unit_tests", "configuration_validation"]
    assert result["missing"] == ["dependency_validation", "integration_tests"]
    assert result["allowed"] is False


def test_raise_to_high_invalidates_old_approval(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    record(client, cid, all_passed("HIGH"))
    approve(client, cid)
    client.post(f"/api/changes/{cid}/reassess", json={"impact": 50, "criticality": 40})
    assert gate(client, cid)["risk_level"] == "MEDIUM"
    client.post(f"/api/changes/{cid}/reassess", json={"impact": 95, "criticality": 95})
    result = gate(client, cid)
    assert result["risk_level"] == "HIGH"
    assert result["approval"] is None
    assert result["missing"] == ["expanded_smoke_tests"]
    assert result["allowed"] is False
    history = client.get(f"/api/changes/{cid}/approvals").json()
    assert history[0]["invalidated_at"] is not None


def test_same_tier_reassess_keeps_results(client: TestClient, make_change) -> None:
    cid = make_change("MEDIUM")["change_id"]
    record(client, cid, all_passed("MEDIUM"))
    res = client.post(f"/api/changes/{cid}/reassess", json={"history": 50})
    assert res.json()["risk_level"] == "MEDIUM"
    assert res.json()["invalidated_checks"] == []
    assert gate(client, cid)["allowed"] is True


def test_reassess_audit_has_old_and_new(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    client.post(
        f"/api/changes/{cid}/reassess",
        json={"impact": 100, "complexity": 100, "criticality": 100, "history": 100},
    )
    event = client.get(f"/api/changes/{cid}/audit").json()[-1]
    assert event["event"] == "RISK_REASSESSED"
    details = json.loads(event["details"])
    assert details == {
        "old_score": 20.0,
        "old_level": "LOW",
        "new_score": 100.0,
        "new_level": "HIGH",
        "tier_changed": True,
        "invalidated_checks": [
            "dependency_validation",
            "integration_tests",
            "expanded_smoke_tests",
            "manual_approval",
        ],
    }


# --- Override --------------------------------------------------------------


def test_override_writes_audit_event(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    res = client.post(
        f"/api/changes/{cid}/gate-overrides",
        json={"actor": "ops-lead", "reason": "Sev1 hotfix, approver offline"},
    )
    assert res.status_code == 201
    assert res.json()["gate"]["allowed"] is False
    event = client.get(f"/api/changes/{cid}/audit").json()[-1]
    assert event["event"] == "GATE_OVERRIDDEN"
    details = json.loads(event["details"])
    assert details["actor"] == "ops-lead"
    assert "HIGH risk change has no approval" in details["gate_reasons"]


def test_override_requires_real_reason(client: TestClient, make_change) -> None:
    cid = make_change("HIGH")["change_id"]
    res = client.post(f"/api/changes/{cid}/gate-overrides", json={"actor": "x", "reason": "ok"})
    assert res.status_code == 422

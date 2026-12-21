"""Authentication, roles, approver identity, audit actor, rate limits, input hardening."""

from __future__ import annotations

import csv
import io
import json
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from app import auth, ratelimit
from scripts import manage_keys

CHANGE = {
    "title": "Auth change",
    "description": "auth test change",
    "impact": 95,
    "complexity": 90,
    "criticality": 95,
    "history": 90,
}


@pytest.fixture
def keys(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Dict[str, str]:
    monkeypatch.setenv("AUTH_ENABLED", "true")
    return {role: auth.create_key(f"{role}-user", role, actor="test") for role in auth.ROLES}


def h(key: str) -> Dict[str, str]:
    return {"X-API-Key": key}


@pytest.fixture
def change_id(client: TestClient, keys: Dict[str, str]) -> int:
    res = client.post("/api/changes", json=CHANGE, headers=h(keys["submitter"]))
    assert res.status_code == 201
    return int(res.json()["change_id"])


# --- 401 ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/api/changes"),
        ("post", "/api/changes"),
        ("get", "/api/reports/summary"),
        ("get", "/api/changes/1/gate"),
        ("get", "/api/reports/export"),
    ],
)
def test_missing_key_401(client: TestClient, keys: Dict[str, str], method: str, path: str) -> None:
    res = getattr(client, method)(path)
    assert res.status_code == 401
    assert res.headers["www-authenticate"] == "ApiKey"


@pytest.mark.parametrize("bad", ["nope", "bits_abc_def", "bits__", "Bearer x"])
def test_invalid_key_401(client: TestClient, keys: Dict[str, str], bad: str) -> None:
    assert client.get("/api/changes", headers=h(bad)).status_code == 401


def test_wrong_secret_for_real_key_id_401(client: TestClient, keys: Dict[str, str]) -> None:
    prefix, key_id, _ = keys["admin"].split("_", 2)
    assert client.get("/api/changes", headers=h(f"{prefix}_{key_id}_wrong")).status_code == 401


def test_revoked_key_401(client: TestClient, keys: Dict[str, str]) -> None:
    key_id = keys["submitter"].split("_", 2)[1]
    assert client.get("/api/changes", headers=h(keys["submitter"])).status_code == 200
    assert auth.revoke_key(key_id)
    assert client.get("/api/changes", headers=h(keys["submitter"])).status_code == 401


@pytest.mark.parametrize("path", ["/", "/api/health"])
def test_health_is_public(client: TestClient, keys: Dict[str, str], path: str) -> None:
    assert client.get(path).status_code == 200


# --- 403 / happy path matrix -------------------------------------------------------


def test_submitter_matrix(client: TestClient, keys: Dict[str, str], change_id: int) -> None:
    k = h(keys["submitter"])
    assert client.get(f"/api/changes/{change_id}", headers=k).status_code == 200
    assert (
        client.post(
            f"/api/changes/{change_id}/validation-runs",
            headers=k,
            json={"check_name": "unit_tests", "status": "PASSED"},
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/changes/{change_id}/pipeline-runs", headers=k, json={"build_status": "SUCCESS"}
        ).status_code
        == 201
    )
    assert client.post(f"/api/changes/{change_id}/reassess", headers=k).status_code == 200
    assert (
        client.post(
            f"/api/changes/{change_id}/approvals", headers=k, json={"decision": "APPROVED"}
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/changes/{change_id}/gate-overrides",
            headers=k,
            json={"reason": "long enough reason"},
        ).status_code
        == 403
    )
    assert client.get("/api/reports/export", headers=k).status_code == 403


def test_approver_matrix(client: TestClient, keys: Dict[str, str], change_id: int) -> None:
    k = h(keys["approver"])
    assert client.get(f"/api/changes/{change_id}/gate", headers=k).status_code == 200
    assert (
        client.post(
            f"/api/changes/{change_id}/approvals", headers=k, json={"decision": "APPROVED"}
        ).status_code
        == 201
    )
    assert client.post("/api/changes", headers=k, json=CHANGE).status_code == 403
    assert (
        client.post(
            f"/api/changes/{change_id}/validation-runs",
            headers=k,
            json={"check_name": "unit_tests", "status": "PASSED"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/changes/{change_id}/gate-overrides",
            headers=k,
            json={"reason": "long enough reason"},
        ).status_code
        == 403
    )
    assert client.get("/api/reports/export", headers=k).status_code == 403


def test_admin_can_do_everything(client: TestClient, keys: Dict[str, str], change_id: int) -> None:
    k = h(keys["admin"])
    assert client.post("/api/changes", headers=k, json=CHANGE).status_code == 201
    assert (
        client.post(
            f"/api/changes/{change_id}/approvals", headers=k, json={"decision": "APPROVED"}
        ).status_code
        == 201
    )
    assert (
        client.post(
            f"/api/changes/{change_id}/gate-overrides",
            headers=k,
            json={"reason": "Sev1 hotfix now"},
        ).status_code
        == 201
    )
    assert client.get("/api/reports/export", headers=k).status_code == 200


# --- Identity and actor ------------------------------------------------------------------


def test_approver_identity_comes_from_key(
    client: TestClient, keys: Dict[str, str], change_id: int
) -> None:
    res = client.post(
        f"/api/changes/{change_id}/approvals",
        headers=h(keys["approver"]),
        json={"approver": "mallory", "decision": "APPROVED", "justification": "fine"},
    )
    approval = res.json()
    assert approval["approver"] == "approver-user"
    assert approval["key_id"] == keys["approver"].split("_", 2)[1]
    assert approval["on_behalf_of"] == "mallory"  # recorded, but never as the approver
    assert approval["created_at"]


def test_audit_records_actor(client: TestClient, keys: Dict[str, str], change_id: int) -> None:
    client.post(
        f"/api/changes/{change_id}/approvals",
        headers=h(keys["approver"]),
        json={"decision": "REJECTED", "justification": "no rollback plan"},
    )
    client.post(
        f"/api/changes/{change_id}/gate-overrides",
        headers=h(keys["admin"]),
        json={"actor": "someone-else", "reason": "Sev1 outage hotfix"},
    )
    events = client.get(f"/api/changes/{change_id}/audit", headers=h(keys["admin"])).json()
    actors = {e["event"]: e["actor"] for e in events}
    assert actors["CHANGE_CREATED"] == "submitter-user"
    assert actors["APPROVAL_REJECTED"] == "approver-user"
    assert actors["GATE_OVERRIDDEN"] == "admin-user"
    assert json.loads(events[-1]["details"])["actor"] == "admin-user"


def test_dev_profile_actor(client: TestClient) -> None:
    cid = client.post("/api/changes", json=CHANGE).json()["change_id"]
    assert client.get(f"/api/changes/{cid}/audit").json()[0]["actor"] == auth.DEV_ACTOR


def test_dev_profile_requires_body_approver(client: TestClient) -> None:
    cid = client.post("/api/changes", json=CHANGE).json()["change_id"]
    assert (
        client.post(f"/api/changes/{cid}/approvals", json={"decision": "APPROVED"}).status_code
        == 422
    )


def test_keys_are_stored_hashed(client: TestClient, keys: Dict[str, str]) -> None:
    from app.db import reader

    secret = keys["admin"].split("_", 2)[2]
    with reader() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM api_keys")]
    assert len(rows) == 3
    assert all(secret not in json.dumps(r) for r in rows)
    assert len({r["salt"] for r in rows}) == 3


def test_auth_enabled_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTH_ENABLED")
    assert auth.auth_enabled() is True  # secure by default
    for off in ("false", "0", "no", "OFF"):
        monkeypatch.setenv("AUTH_ENABLED", off)
        assert auth.auth_enabled() is False


# --- Rate limiting -----------------------------------------------------------------------


def test_write_rate_limit(
    client: TestClient, keys: Dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "3")
    ratelimit.reset()
    k = h(keys["submitter"])
    codes = [client.post("/api/changes", headers=k, json=CHANGE).status_code for _ in range(4)]
    assert codes == [201, 201, 201, 429]
    limited = client.post("/api/changes", headers=k, json=CHANGE)
    assert int(limited.headers["retry-after"]) >= 1
    # Reads are not limited; another key has its own bucket.
    assert client.get("/api/changes", headers=k).status_code == 200
    assert client.post("/api/changes", headers=h(keys["admin"]), json=CHANGE).status_code == 201


# --- Input hardening ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("field", "size"),
    [("title", 151), ("description", 5001)],
)
def test_length_limits(client: TestClient, field: str, size: int) -> None:
    assert client.post("/api/changes", json={**CHANGE, field: "x" * size}).status_code == 422


def test_evidence_and_details_limits(client: TestClient) -> None:
    cid = client.post("/api/changes", json=CHANGE).json()["change_id"]
    assert (
        client.post(
            f"/api/changes/{cid}/validation-runs",
            json={"check_name": "unit_tests", "status": "PASSED", "evidence": "e" * 20001},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/changes/{cid}/pipeline-runs",
            json={"build_status": "SUCCESS", "details": "d" * 2001},
        ).status_code
        == 422
    )


@pytest.mark.parametrize("title", ['=HYPERLINK("http://x")', "+cmd", "-2+3", "@SUM(A1)"])
def test_csv_formula_injection_neutralised(client: TestClient, title: str) -> None:
    client.post("/api/changes", json={**CHANGE, "title": title})
    rows = list(csv.reader(io.StringIO(client.get("/api/reports/export").text)))
    assert rows[1][1] == "'" + title


def test_csv_plain_titles_untouched(client: TestClient) -> None:
    client.post("/api/changes", json={**CHANGE, "title": "Normal title"})
    rows = list(csv.reader(io.StringIO(client.get("/api/reports/export").text)))
    assert rows[1][1] == "Normal title"


# --- manage_keys script ------------------------------------------------------------------


def test_manage_keys_cli(db_path: object, capsys: pytest.CaptureFixture) -> None:
    assert manage_keys.main(["create", "--name", "jenkins", "--role", "submitter"]) == 0
    key = capsys.readouterr().out.strip()
    assert key.startswith("bits_")
    assert auth.authenticate(key) == auth.Principal("jenkins", "submitter", key.split("_", 2)[1])
    assert manage_keys.main(["list"]) == 0
    listing = capsys.readouterr().out
    assert "jenkins" in listing and "active" in listing and key.split("_", 2)[2] not in listing
    assert manage_keys.main(["revoke", key.split("_", 2)[1]]) == 0
    assert auth.authenticate(key) is None
    assert manage_keys.main(["revoke", "doesnotexist"]) == 1
    with pytest.raises(SystemExit):
        manage_keys.main(["create", "--name", "x", "--role", "root"])

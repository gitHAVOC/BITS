"""Sample app fault injection (in-process; the smoke suite covers real HTTP)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from sample_app import main as sample


@pytest.fixture
def app_client() -> TestClient:
    return TestClient(sample.app)


def deploy_version(version: str) -> None:
    import os

    with open(os.environ["VERSION_FILE"], "w", encoding="utf-8") as file:
        file.write(version)


def test_default_behaviour_unchanged(app_client: TestClient) -> None:
    assert app_client.get("/health").json() == {"status": "UP", "version": "v1"}
    assert app_client.get("/").json() == {"application": "Sample Application", "version": "v1"}


@pytest.mark.parametrize(
    ("mode", "status_code", "body"),
    [
        ("bad-health", 200, {"status": "DOWN", "version": "v1"}),
        ("bad-version", 200, {"status": "UP", "version": "v1-unexpected"}),
        ("crash", 500, {"detail": "injected fault: crash"}),
    ],
)
def test_fault_mode_env(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch, mode: str, status_code: int, body: dict
) -> None:
    monkeypatch.setenv("FAULT_MODE", mode)
    res = app_client.get("/health")
    assert (res.status_code, res.json()) == (status_code, body)


def test_slow_mode_sleeps(app_client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    slept: list = []
    monkeypatch.setenv("FAULT_MODE", "slow")
    monkeypatch.setattr(sample.time, "sleep", slept.append)
    assert app_client.get("/health").json()["status"] == "UP"
    assert slept == [6.0]


def test_fault_through_special_version(app_client: TestClient) -> None:
    deploy_version("v2-fault-bad-health")
    assert app_client.get("/health").json()["status"] == "DOWN"
    deploy_version("v1")
    assert app_client.get("/health").json() == {"status": "UP", "version": "v1"}


def test_unknown_fault_name_is_ignored(
    app_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAULT_MODE", "explode")
    deploy_version("v2-fault-nope")
    assert app_client.get("/health").json()["status"] == "UP"

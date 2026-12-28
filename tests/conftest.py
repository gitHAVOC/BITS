"""Shared fixtures.

Every test runs against its own temporary SQLite file and its own version files, so no test
can touch ``data/framework.db`` (CLAUDE.md invariant 5). Markers are assigned by directory:
``tests/unit`` -> ``unit``, ``tests/integration`` -> ``integration``, ``tests/smoke`` -> ``smoke``.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Dict, Iterator

import pytest
from fastapi.testclient import TestClient

from app import ratelimit
from app.db import initialize_db
from app.main import app

MARKER_BY_DIR = {"unit": "unit", "integration": "integration", "smoke": "smoke"}

LOW = {"impact": 20, "complexity": 20, "criticality": 20, "history": 20}  # 20.0
MEDIUM = {"impact": 60, "complexity": 50, "criticality": 50, "history": 40}  # 52.0
HIGH = {"impact": 95, "complexity": 90, "criticality": 95, "history": 90}  # 93.0
TIER_FACTORS = {"LOW": LOW, "MEDIUM": MEDIUM, "HIGH": HIGH}


def pytest_collection_modifyitems(config: pytest.Config, items: list) -> None:
    run_iis = os.environ.get("RUN_IIS_TESTS") == "1"
    skip_iis = pytest.mark.skip(reason="needs a Windows host with IIS (set RUN_IIS_TESTS=1)")
    for item in items:
        if "iis" in item.keywords and not run_iis:
            item.add_marker(skip_iis)
        parts = Path(str(item.fspath)).parts
        for directory, marker in MARKER_BY_DIR.items():
            if directory in parts:
                item.add_marker(getattr(pytest.mark, marker))


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    # Skip physical disk flushes for disposable test databases on Windows.
    # SQLite transactions, constraints and the production connection remain intact.
    if os.name == "nt":
        from app import db as database

        original = database.connect

        def temporary_connection(path=None):
            conn = original(path)
            if not path or Path(path).parent == tmp_path:
                conn.execute("PRAGMA synchronous=OFF")
            return conn

        monkeypatch.setattr(database, "connect", temporary_connection)
    db = tmp_path / "framework.db"
    monkeypatch.setenv("DB_PATH", str(db))
    monkeypatch.setenv("VERSION_FILE", str(tmp_path / "current_version.txt"))
    monkeypatch.setenv("BACKUP_FILE", str(tmp_path / "previous_version.txt"))
    monkeypatch.setenv("VERSION_HISTORY_FILE", str(tmp_path / "version_history.txt"))
    monkeypatch.delenv("INJECT_FAILURE", raising=False)
    monkeypatch.delenv("FAULT_MODE", raising=False)
    monkeypatch.delenv("FRAMEWORK_API_KEY", raising=False)
    monkeypatch.delenv("DEPLOY_ADAPTER", raising=False)
    # Server settings a parent process may have set (the console's job runner, CI, a shell).
    for name in (
        "JOBS_ENABLED",
        "JOBS_API_URL",
        "SAMPLE_APP_URL",
        "CORS_ORIGINS",
        "VERIFY_RETRIES",
        "VERIFY_BACKOFF",
        "VERIFY_TIMEOUT",
        "DEPLOY_ACTOR",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.delenv("ARTIFACT_ROOT", raising=False)
    # Development profile by default; tests/integration/test_auth.py turns auth on.
    monkeypatch.setenv("AUTH_ENABLED", "false")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1000000")
    ratelimit.reset()
    return db


@pytest.fixture
def db_path(isolated_env: Path) -> Path:
    initialize_db()
    return isolated_env


@pytest.fixture
def client(isolated_env: Path) -> Iterator[TestClient]:
    # Context manager so the lifespan handler (schema initialisation) actually runs.
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def make_change(client: TestClient) -> Callable[..., Dict]:
    def _make(tier: str = "LOW", title: str = "Sample change", **overrides: int) -> Dict:
        payload = {"title": title, "description": f"{tier} test change", **TIER_FACTORS[tier]}
        payload.update(overrides)
        response = client.post("/api/changes", json=payload)
        assert response.status_code == 201, response.text
        return response.json()

    return _make

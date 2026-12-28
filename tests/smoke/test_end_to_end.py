"""End-to-end smoke tests: real uvicorn processes on ephemeral ports.

These are the ``expanded_smoke_tests`` check. They do not overlap with unit or integration
tests: nothing here uses TestClient; everything goes over real HTTP between processes.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Iterator

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def start_service(module: str, env: Dict[str, str]) -> Iterator[str]:
    port = free_port()
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            f"{module}:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=str(REPO),
        env={**os.environ, **env},
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            if httpx.get(url + "/", timeout=1).status_code < 500:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        proc.kill()
        raise RuntimeError(f"{module} did not start: {proc.stdout.read() if proc.stdout else ''}")
    try:
        yield url
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.fixture
def sample_app(tmp_path: Path) -> Iterator[str]:
    yield from start_service("sample_app.main", {"VERSION_FILE": os.environ["VERSION_FILE"]})


@pytest.fixture
def framework(tmp_path: Path) -> Iterator[str]:
    yield from start_service("app.main", {"DB_PATH": os.environ["DB_PATH"]})


def test_sample_app_root_and_health(sample_app: str) -> None:
    root = httpx.get(sample_app + "/").json()
    assert httpx.get(sample_app + "/quote?quantity=2").json()["paise"] == 25000
    assert "Order calculator" in httpx.get(sample_app + "/store").text
    assert root == {"application": "Sample Application", "version": "v1"}
    health = httpx.get(sample_app + "/health").json()
    assert health == {"status": "UP", "version": "v1"}


def test_framework_registers_change_over_http(framework: str) -> None:
    assert httpx.get(framework + "/api/health").json()["status"] == "UP"
    created = httpx.post(
        framework + "/api/changes",
        json={
            "title": "Smoke change",
            "description": "end to end smoke",
            "impact": 95,
            "complexity": 90,
            "criticality": 95,
            "history": 90,
        },
    ).json()
    assert (created["risk_score"], created["risk_level"]) == (93.0, "HIGH")
    policy = httpx.get(f"{framework}/api/changes/{created['change_id']}/policy").json()
    assert policy["manual_approval_required"] is True


def run_script(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *args],
        cwd=str(REPO),
        text=True,
        capture_output=True,
        env=dict(os.environ),
        timeout=60,
    )


def test_deploy_and_rollback_against_live_app(sample_app: str) -> None:
    deployed = run_script("scripts/deploy.py", "deploy", "--version", "v2", "--url", sample_app)
    assert deployed.returncode == 0, deployed.stdout + deployed.stderr
    assert httpx.get(sample_app + "/health").json()["version"] == "v2"
    rolled = run_script("scripts/deploy.py", "rollback", "--url", sample_app)
    assert rolled.returncode == 0, rolled.stdout + rolled.stderr
    assert httpx.get(sample_app + "/health").json()["version"] == "v1"


def test_deploy_to_dead_target_rolls_back_cleanly(tmp_path: Path) -> None:
    dead = f"http://127.0.0.1:{free_port()}"
    result = run_script(
        "scripts/deploy.py",
        "deploy",
        "--version",
        "v2",
        "--url",
        dead,
        "--retries",
        "1",
        "--backoff",
        "0.05",
    )
    assert result.returncode == 2
    assert "Traceback" not in result.stdout + result.stderr


def test_gate_blocks_then_allows_real_deploy(framework: str, sample_app: str) -> None:
    created = httpx.post(
        framework + "/api/changes",
        json={
            "title": "Gate smoke",
            "description": "gate end to end",
            "impact": 95,
            "complexity": 90,
            "criticality": 95,
            "history": 90,
        },
    ).json()
    cid = str(created["change_id"])
    env_args = ("--api-url", framework, "--url", sample_app, "--version", "v3")
    refused = run_script("scripts/deploy.py", "deploy", "--change-id", cid, *env_args)
    assert refused.returncode == 3, refused.stdout + refused.stderr
    assert "gate closed" in refused.stdout
    assert httpx.get(sample_app + "/health").json()["version"] == "v1"

    for check in (
        "unit_tests",
        "configuration_validation",
        "dependency_validation",
        "integration_tests",
        "expanded_smoke_tests",
    ):
        httpx.post(
            f"{framework}/api/changes/{cid}/validation-runs",
            json={"check_name": check, "status": "PASSED"},
        )
    httpx.post(
        f"{framework}/api/changes/{cid}/approvals",
        json={"approver": "smoke", "decision": "APPROVED", "justification": "ok"},
    )
    allowed = run_script("scripts/deploy.py", "deploy", "--change-id", cid, *env_args)
    assert allowed.returncode == 0, allowed.stdout + allowed.stderr
    assert httpx.get(sample_app + "/health").json()["version"] == "v3"


@pytest.mark.parametrize("mode", ["bad-health", "bad-version", "slow", "crash"])
def test_each_fault_mode_triggers_rollback_and_is_recorded(
    framework: str, tmp_path: Path, mode: str
) -> None:
    gen = start_service(
        "sample_app.main",
        {"VERSION_FILE": os.environ["VERSION_FILE"], "FAULT_SLOW_SECONDS": "2"},
    )
    sample = next(gen)
    try:
        cid = str(
            httpx.post(
                framework + "/api/changes",
                json={
                    "title": f"Fault {mode}",
                    "description": "fault smoke",
                    "impact": 10,
                    "complexity": 10,
                    "criticality": 10,
                    "history": 10,
                },
            ).json()["change_id"]
        )
        result = run_script(
            "scripts/deploy.py",
            "deploy",
            "--version",
            f"v2-fault-{mode}",
            "--url",
            sample,
            "--retries",
            "1",
            "--backoff",
            "0.05",
            "--timeout",
            "1",
        )
        assert result.returncode == 1, result.stdout + result.stderr
        assert "Rollback verified" in result.stdout
        assert httpx.get(sample + "/health", timeout=5).json() == {"status": "UP", "version": "v1"}
        recorded = run_script(
            "scripts/fwctl.py",
            "--api-url",
            framework,
            "record-pipeline",
            "--change-id",
            cid,
            "--build-status",
            "FAILED",
            "--deployment-status",
            "FAILED",
            "--verification-status",
            "FAILED",
            "--rollback-status",
            "SUCCESS",
            "--details",
            f"fault {mode}",
            "--duration-ms",
            "1234",
        )
        assert recorded.returncode == 0, recorded.stderr
        run = httpx.get(f"{framework}/api/changes/{cid}/pipeline-runs").json()[0]
        assert (run["rollback_status"], run["duration_ms"]) == ("SUCCESS", 1234)
    finally:
        gen.close()


def test_scripts_authenticate_against_secured_framework(tmp_path: Path) -> None:
    from app import auth
    from app.db import initialize_db

    initialize_db()  # DB_PATH points at this test's database
    submitter = auth.create_key("jenkins", "submitter", actor="smoke")
    approver = auth.create_key("jenkins-approvals", "approver", actor="smoke")
    gen = start_service("app.main", {"DB_PATH": os.environ["DB_PATH"], "AUTH_ENABLED": "true"})
    framework = next(gen)
    try:
        assert httpx.get(framework + "/api/health").status_code == 200
        assert httpx.post(framework + "/api/changes", json={}).status_code == 401
        cid = httpx.post(
            framework + "/api/changes",
            headers={"X-API-Key": submitter},
            json={
                "title": "Secure smoke",
                "description": "auth end to end",
                "impact": 95,
                "complexity": 90,
                "criticality": 95,
                "history": 90,
            },
        ).json()["change_id"]

        def script(key: str, *args: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [sys.executable, *args],
                cwd=str(REPO),
                text=True,
                capture_output=True,
                env={**os.environ, "FRAMEWORK_API_KEY": key},
                timeout=60,
            )

        planned = script(
            submitter,
            "scripts/validate.py",
            "--change-id",
            str(cid),
            "--dry-run",
            "--api-url",
            framework,
        )
        assert planned.returncode == 0, planned.stderr
        denied = script(
            "bits_bad_key",
            "scripts/fwctl.py",
            "--api-url",
            framework,
            "gate",
            "--change-id",
            str(cid),
        )
        assert denied.returncode == 2 and "HTTP 401" in denied.stderr
        approved = subprocess.run(
            [
                sys.executable,
                "scripts/fwctl.py",
                "--api-url",
                framework,
                "approve",
                "--change-id",
                str(cid),
                "--decision",
                "APPROVED",
            ],
            cwd=str(REPO),
            text=True,
            capture_output=True,
            timeout=60,
            env={
                **os.environ,
                "FRAMEWORK_API_KEY": approver,
                "APPROVAL_APPROVER": "alice",
                "APPROVAL_JUSTIFICATION": "CAB ok",
            },
        )
        assert approved.returncode == 0, approved.stderr
        latest = httpx.get(
            f"{framework}/api/changes/{cid}/approvals", headers={"X-API-Key": submitter}
        ).json()[0]
        assert (latest["approver"], latest["on_behalf_of"]) == ("jenkins-approvals", "alice")
    finally:
        gen.close()


def test_dashboard_is_served(framework: str) -> None:
    redirect = httpx.get(framework + "/dashboard", follow_redirects=False)
    assert redirect.status_code in (307, 308)
    page = httpx.get(framework + "/dashboard/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert '<main id="app"' in page.text
    for asset in ("app.js", "styles.css"):
        assert httpx.get(f"{framework}/dashboard/{asset}").status_code == 200


def test_dashboard_page_is_public_but_data_is_not(tmp_path: Path) -> None:
    gen = start_service("app.main", {"DB_PATH": os.environ["DB_PATH"], "AUTH_ENABLED": "true"})
    framework = next(gen)
    try:
        assert httpx.get(framework + "/dashboard/").status_code == 200
        assert httpx.get(framework + "/api/changes?page=1").status_code == 401
    finally:
        gen.close()


def test_artifact_adapter_against_live_app(tmp_path: Path) -> None:
    root = tmp_path / "artifacts"
    env = {**os.environ, "ARTIFACT_ROOT": str(root), "DEPLOY_ADAPTER": "artifact"}
    for version in ("v1", "v2", "v3-fault-bad-version"):
        packaged = subprocess.run(
            [sys.executable, "scripts/deploy.py", "package", "--version", version],
            cwd=str(REPO),
            env=env,
            text=True,
            capture_output=True,
            timeout=60,
        )
        assert packaged.returncode == 0, packaged.stderr
    gen = start_service("sample_app.main", {"ARTIFACT_ROOT": str(root)})
    sample = next(gen)
    try:

        def deploy(version: str) -> subprocess.CompletedProcess:
            return subprocess.run(
                [
                    sys.executable,
                    "scripts/deploy.py",
                    "deploy",
                    "--version",
                    version,
                    "--url",
                    sample,
                    "--retries",
                    "1",
                    "--backoff",
                    "0.05",
                ],
                cwd=str(REPO),
                env=env,
                text=True,
                capture_output=True,
                timeout=60,
            )

        assert deploy("v1").returncode == 0
        assert deploy("v2").returncode == 0
        assert httpx.get(sample + "/health").json() == {"status": "UP", "version": "v2"}
        broken = deploy("v3-fault-bad-version")
        assert broken.returncode == 1, broken.stdout
        assert httpx.get(sample + "/health").json() == {"status": "UP", "version": "v2"}
        if os.name != "nt":
            assert os.readlink(root / "current") == "v2"
        assert (root / "current" / "VERSION").read_text() == "v2"
        assert httpx.get(sample + "/quote?quantity=2").json() == {"version": "v2", "paise": 25000}
    finally:
        gen.close()


def test_console_jobs_run_the_real_scripts(tmp_path: Path) -> None:
    """The console's job API drives validate.py and deploy.py against live services."""
    sample_gen = start_service("sample_app.main", {"VERSION_FILE": os.environ["VERSION_FILE"]})
    sample = next(sample_gen)
    api_gen = start_service(
        "app.main",
        {"DB_PATH": os.environ["DB_PATH"], "JOBS_ENABLED": "true", "SAMPLE_APP_URL": sample},
    )
    api = next(api_gen)

    def run_job(body: dict) -> dict:
        job = httpx.post(api + "/api/jobs", json=body).json()
        deadline = time.time() + 120
        while time.time() < deadline:
            job = httpx.get(f"{api}/api/jobs/{job['id']}").json()
            if job["status"] in ("succeeded", "failed"):
                return job
            time.sleep(0.3)
        raise AssertionError(f"job {job['id']} did not finish: {job}")

    try:
        cid = httpx.post(
            api + "/api/changes",
            json={
                "title": "Console smoke",
                "description": "console jobs end to end",
                "impact": 10,
                "complexity": 10,
                "criticality": 10,
                "history": 10,
            },
        ).json()["change_id"]
        validated = run_job({"kind": "validate", "change_id": cid})
        assert validated["exit_code"] == 0, validated["output"]
        assert "unit_tests: PASSED" in validated["output"]
        assert httpx.get(f"{api}/api/changes/{cid}/gate").json()["allowed"] is True

        faulty = run_job(
            {"kind": "deploy", "change_id": cid, "version": "v2", "fault": "bad-health"}
        )
        assert faulty["exit_code"] == 1, faulty["output"]
        assert faulty["meaning"] == "verification failed, rolled back"
        good = run_job({"kind": "deploy", "change_id": cid, "version": "v3"})
        assert good["exit_code"] == 0, good["output"]
        target = httpx.get(api + "/api/target").json()
        assert (target["reachable"], target["version"], target["status"]) == (True, "v3", "UP")
    finally:
        api_gen.close()
        sample_gen.close()


def test_cors_and_private_network_preflight_for_hosted_console(tmp_path: Path) -> None:
    origin = "https://githavoc.github.io"
    gen = start_service("app.main", {"DB_PATH": os.environ["DB_PATH"], "CORS_ORIGINS": origin})
    api = next(gen)
    try:
        preflight = httpx.options(
            api + "/api/config",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "x-api-key",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin
        assert preflight.headers["access-control-allow-private-network"] == "true"
        assert "x-api-key" in preflight.headers["access-control-allow-headers"].lower()
        simple = httpx.get(api + "/api/config", headers={"Origin": origin})
        assert simple.headers["access-control-allow-origin"] == origin
        other = httpx.options(
            api + "/api/config",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Private-Network": "true",
            },
        )
        # A disallowed origin must not be granted access. (Starlette 1.x answers 400 and may
        # still echo allow-private-network; without allow-origin the browser refuses anyway.)
        assert other.headers.get("access-control-allow-origin") not in ("https://evil.example", "*")
        assert (
            other.status_code == 400 or "access-control-allow-private-network" not in other.headers
        )
    finally:
        gen.close()


def test_cors_origin_with_trailing_slash_still_matches(tmp_path: Path) -> None:
    """CORS_ORIGINS=https://githavoc.github.io/ (with a slash) must allow the real origin."""
    gen = start_service(
        "app.main",
        {"DB_PATH": os.environ["DB_PATH"], "CORS_ORIGINS": "https://githavoc.github.io/"},
    )
    api = next(gen)
    try:
        res = httpx.options(
            api + "/api/config",
            headers={
                "Origin": "https://githavoc.github.io",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert res.status_code == 200
        assert res.headers["access-control-allow-origin"] == "https://githavoc.github.io"
    finally:
        gen.close()

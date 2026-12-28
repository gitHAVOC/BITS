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


def test_jenkins_registration_and_archive(client, tmp_path, monkeypatch, capsys):
    import json
    import sys
    from pathlib import Path

    from scripts import ci_evidence
    from scripts._common import ApiClient

    monkeypatch.setattr(ci_evidence, "ApiClient", lambda _: ApiClient("http://testserver", client))
    monkeypatch.setattr(
        ci_evidence.subprocess, "check_output", lambda *a, **k: "abc123 Test release"
    )
    metadata = Path("change.json").read_bytes()
    monkeypatch.chdir(tmp_path)
    Path("change.json").write_bytes(metadata)
    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path / "packages"))
    Path("sample_app/store").mkdir(parents=True)
    monkeypatch.setattr(sys, "argv", ["ci", "baseline"])
    ci_evidence.main()
    assert Path("packages/current/VERSION").read_text() == "baseline"
    monkeypatch.setattr(sys, "argv", ["ci", "register"])
    ci_evidence.main()
    cid = int(capsys.readouterr().out.strip())
    monkeypatch.setattr(sys, "argv", ["ci", "export", "--id", str(cid)])
    ci_evidence.main()
    report = json.loads(Path("evidence/change.json").read_text())
    assert "abc123" in report["change"]["description"]
    assert report["audit"] and not report["gate"]["allowed"]


def test_research_tables_and_measurements():
    from scripts import benchmark
    from scripts import render_evaluation as render

    source = render.REPO / "results" / "full-n30-s42"
    report = render.render(source)
    assert "50.41" in report and "LOW" in report
    assert render.p_text("") == "n/a"
    assert benchmark.parse_args(["--extended", "--sample-only"]).extended


def test_benchmark_summary(tmp_path):
    import json

    from scripts.study import summarize

    (tmp_path / "manifest.json").write_text('{"seed":42}')
    (tmp_path / "summary.csv").write_text(
        "experiment,tier,runs,defects_detected,defects_injected,"
        "rollback_successes,unhealthy_after_pipeline,avg_checks_executed\n"
        "C,ALL,1,1,1,0,0,3\n"
    )
    row = {
        "scenario": 1,
        "experiment": "C",
        "tier": "LOW",
        "equal_weight_tier": "MEDIUM",
        "coverage_pct": 100,
        "unnecessary_pct": 0,
        "registration_validation_overhead_ms": 11,
        "failure_blocked": True,
        "detection_ms": None,
    }
    (tmp_path / "evaluation.json").write_text(json.dumps([row]))
    result = summarize(tmp_path)
    assert result["reclassified"] == 1
    assert result["results"][0]["detection"] is None
    assert result["results"][0]["blocked"] == 1

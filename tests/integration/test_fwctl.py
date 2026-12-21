"""scripts/fwctl.py: payloads are built in Python, not shell-escaped strings."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from scripts import fwctl

BASE = ["--api-url", "http://testserver"]


def test_policy_field(client: TestClient, make_change, capsys: pytest.CaptureFixture) -> None:
    cid = make_change("HIGH")["change_id"]
    assert (
        fwctl.main([*BASE, "policy", "--change-id", str(cid), "--field", "risk_level"], http=client)
        == 0
    )
    assert capsys.readouterr().out.strip() == "HIGH"


def test_record_pipeline_with_awkward_details(client: TestClient, make_change) -> None:
    cid = make_change("LOW")["change_id"]
    details = 'it\'s "quoted" $HOME `ls` ; rm -rf / && echo {json}'
    rc = fwctl.main(
        [
            *BASE,
            "record-pipeline",
            "--change-id",
            str(cid),
            "--build-status",
            "FAILED",
            "--rollback-status",
            "SUCCESS",
            "--details",
            details,
        ],
        http=client,
    )
    assert rc == 0
    run = client.get(f"/api/changes/{cid}/pipeline-runs").json()[0]
    assert run["details"] == details
    assert run["build_status"] == "FAILED"


def test_invalid_status_is_one_line_error(
    client: TestClient, make_change, capsys: pytest.CaptureFixture
) -> None:
    cid = make_change("LOW")["change_id"]
    rc = fwctl.main(
        [*BASE, "record-pipeline", "--change-id", str(cid), "--build-status", "NOPE"], http=client
    )
    assert rc == 2
    assert "HTTP 422" in capsys.readouterr().err

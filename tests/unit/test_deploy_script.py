"""scripts/deploy.py: exit-code contract, retries, rollback, bounded history."""

from __future__ import annotations

import os
from typing import Any, Dict, List

import pytest

from scripts import deploy as d

FAST = d.VerifyConfig(retries=2, delay=0.01, timeout=1)


class FakeResponse:
    def __init__(self, status: int, body: Any) -> None:
        self.status_code = status
        self._body = body

    def json(self) -> Any:
        if isinstance(self._body, Exception):
            raise self._body
        return self._body


class FakeHealth:
    """Reports the deployed version unless that version is listed as broken."""

    def __init__(self, broken: tuple = (), down_for: int = 0, unreachable: bool = False) -> None:
        self.broken = broken
        self.down_for = down_for
        self.unreachable = unreachable
        self.calls = 0

    def get(self, url: str, timeout: float = 0) -> FakeResponse:
        self.calls += 1
        if self.unreachable:
            raise ConnectionError("refused")
        if self.calls <= self.down_for:
            return FakeResponse(503, {})
        version = d.read_file(d.version_file(), "v1")
        if version in self.broken:
            return FakeResponse(200, {"status": "DOWN", "version": version})
        return FakeResponse(200, {"status": "UP", "version": version})


def no_sleep(_: float) -> None:
    return None


def test_deploy_success_exit_0() -> None:
    http = FakeHealth()
    assert d.deploy("v2", "http://x", FAST, http, no_sleep) == d.EXIT_OK
    assert d.read_file(d.version_file()) == "v2"
    assert d.read_file(d.backup_file()) == "v1"


def test_verification_failure_rolls_back_exit_1() -> None:
    http = FakeHealth(broken=("v2",))
    assert d.deploy("v2", "http://x", FAST, http, no_sleep) == d.EXIT_ROLLED_BACK
    assert d.read_file(d.version_file()) == "v1"


def test_rollback_also_fails_exit_2() -> None:
    http = FakeHealth(unreachable=True)
    assert d.deploy("v2", "http://x", FAST, http, no_sleep) == d.EXIT_ROLLBACK_FAILED


def test_verify_retries_until_service_is_up() -> None:
    http = FakeHealth(down_for=2)
    d.write_file(d.version_file(), "v1")
    ok, _ = d.verify("http://x", "v1", d.VerifyConfig(retries=3, delay=0.01), http, no_sleep)
    assert ok
    assert http.calls == 3


def test_verify_gives_up_after_retries_with_backoff() -> None:
    delays: List[float] = []
    http = FakeHealth(unreachable=True)
    ok, reason = d.verify(
        "http://x", "v1", d.VerifyConfig(retries=3, delay=0.5), http, delays.append
    )
    assert not ok
    assert "after 4 attempts" in reason
    assert delays == [0.5, 1.0, 2.0]


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (FakeResponse(500, {}), "HTTP 500"),
        (FakeResponse(200, ValueError("bad")), "non-JSON"),
        (FakeResponse(200, {"status": "DOWN", "version": "v1"}), "'DOWN'"),
        (FakeResponse(200, {"status": "UP", "version": "v9"}), "'v9'"),
    ],
)
def test_check_once_reasons(response: FakeResponse, reason: str) -> None:
    class Http:
        def get(self, url: str, timeout: float = 0) -> FakeResponse:
            return response

    ok, message = d.check_once(Http(), "http://x", "v1", 1)
    assert not ok
    assert reason in message


def test_rollback_without_backup_exit_2(capsys: pytest.CaptureFixture) -> None:
    assert d.rollback(None) == d.EXIT_ROLLBACK_FAILED
    assert "no previous version backup" in capsys.readouterr().out


def test_rollback_success_exit_0() -> None:
    d.write_file(d.version_file(), "v3")
    d.write_file(d.backup_file(), "v2")
    assert d.rollback("http://x", FAST, FakeHealth(), no_sleep) == d.EXIT_OK
    assert d.read_file(d.version_file()) == "v2"


def test_history_records_deploys_and_rollbacks() -> None:
    http = FakeHealth(broken=("v3",))
    d.deploy("v2", "http://x", FAST, http, no_sleep)
    d.deploy("v3", "http://x", FAST, http, no_sleep)
    with open(d.history_file(), encoding="utf-8") as f:
        actions = [line.split("\t")[1:4] for line in f.read().splitlines()]
    assert actions == [
        ["deploy", "v1->v2", "SUCCESS"],
        [
            "deploy",
            "v2->v3",
            "VERIFICATION_FAILED: status is 'DOWN', expected 'UP' (after 3 attempts)",
        ],
        ["rollback", "v3->v2", "SUCCESS"],
    ]


def test_history_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERSION_HISTORY_LIMIT", "5")
    for i in range(12):
        d.append_history("deploy", f"v{i}", f"v{i + 1}", "SUCCESS")
    with open(d.history_file(), encoding="utf-8") as f:
        lines = f.read().splitlines()
    assert len(lines) == 5
    assert lines[-1].split("\t")[2] == "v11->v12"


def test_write_file_is_atomic_and_leaves_no_tmp(tmp_path: Any) -> None:
    target = str(tmp_path / "nested" / "v.txt")
    d.write_file(target, "v7")
    assert d.read_file(target) == "v7"
    assert not os.path.exists(target + ".tmp")


def test_main_parses_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: Dict[str, Any] = {}

    def fake_deploy(version: str, url: str, cfg: d.VerifyConfig, skip_verify: bool = False) -> int:
        seen.update(version=version, url=url, retries=cfg.retries, delay=cfg.delay)
        return 0

    monkeypatch.setattr(d, "deploy", fake_deploy)
    rc = d.main(
        ["deploy", "--version", "v5", "--url", "http://y", "--retries", "7", "--backoff", "0.1"]
    )
    assert rc == 0
    assert seen == {"version": "v5", "url": "http://y", "retries": 7, "delay": 0.1}


def test_verify_action(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    d.write_file(d.version_file(), "v4")
    calls: List[str] = []

    def fake_verify(url: str, expected: str, cfg: d.VerifyConfig) -> tuple:
        calls.append(expected)
        return expected == "v4", "checked"

    monkeypatch.setattr(d, "verify", fake_verify)
    assert d.main(["verify", "--url", "http://x"]) == 0
    assert d.main(["verify", "--url", "http://x", "--version", "v9"]) == 1
    assert calls == ["v4", "v9"]
    assert "Verification failed: checked" in capsys.readouterr().out


def test_skip_verify_never_checks_or_rolls_back() -> None:
    http = FakeHealth(unreachable=True)
    assert d.deploy("v2-fault-crash", "http://x", FAST, http, no_sleep, skip_verify=True) == 0
    assert http.calls == 0
    assert d.read_file(d.version_file()) == "v2-fault-crash"
    with open(d.history_file(), encoding="utf-8") as f:
        assert f.read().split("\t")[3].strip() == "UNVERIFIED"

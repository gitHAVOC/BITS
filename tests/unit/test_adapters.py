"""Deployment adapters: a shared contract for every non-IIS adapter, IIS with a fake runner."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Dict, List, Sequence

import pytest

from scripts import deploy as d
from scripts.adapters import AdapterError, CommandResult, HttpVerifier
from scripts.adapters.artifact import ArtifactDirectoryAdapter
from scripts.adapters.iis import IISStagingAdapter, ps_literal
from scripts.adapters.local import LocalVersionFileAdapter


class Response:
    def __init__(self, body: dict, status: int = 200) -> None:
        self.status_code = status
        self._body = body

    def json(self) -> dict:
        return self._body


class AdapterHealth:
    """Reports whatever the adapter has activated; '-fault-' versions are DOWN."""

    def __init__(self) -> None:
        self.adapter = None

    def get(self, url: str, timeout: float = 0) -> Response:
        version = self.adapter.current_version()
        return Response({"status": "DOWN" if "-fault-" in version else "UP", "version": version})


def verifier(http: object) -> HttpVerifier:
    return HttpVerifier(
        "http://target", retries=1, delay=0, timeout=1, http=http, sleep=lambda _: None
    )


def make_local(tmp_path: Path, http: object) -> LocalVersionFileAdapter:
    return LocalVersionFileAdapter(verifier(http))


def make_artifact(tmp_path: Path, http: object) -> ArtifactDirectoryAdapter:
    adapter = ArtifactDirectoryAdapter(verifier(http), root=tmp_path / "artifacts")
    for version in ("v1", "v2", "v3", "v4-fault-crash"):
        adapter.package(version)
    adapter.deploy("v1")
    return adapter


FACTORIES: Dict[str, Callable] = {"local": make_local, "artifact": make_artifact}


@pytest.fixture(params=sorted(FACTORIES))
def adapter(request: pytest.FixtureRequest, tmp_path: Path) -> object:
    http = AdapterHealth()
    made = FACTORIES[request.param](tmp_path, http)
    http.adapter = made
    return made


# --- Contract (every non-IIS adapter) ------------------------------------------------


def test_contract_deploy_switches_version(adapter: object) -> None:
    assert adapter.current_version() == "v1"
    adapter.deploy("v2")
    assert adapter.current_version() == "v2"


def test_contract_rollback_restores_previous(adapter: object) -> None:
    adapter.deploy("v2")
    adapter.deploy("v3")
    adapter.rollback()
    assert adapter.current_version() == "v2"


def test_contract_verify(adapter: object) -> None:
    adapter.deploy("v2")
    assert adapter.verify("v2").ok
    result = adapter.verify("v9")
    assert not result.ok and "expected 'v9'" in result.reason


def test_contract_invalid_version_rejected(adapter: object) -> None:
    with pytest.raises(AdapterError):
        adapter.deploy("../../etc")


def test_contract_shared_exit_codes(adapter: object) -> None:
    cfg = d.VerifyConfig(retries=0, delay=0, timeout=1)
    assert d.deploy("v2", "http://target", cfg, adapter=adapter) == d.EXIT_OK
    assert d.deploy("v4-fault-crash", "http://target", cfg, adapter=adapter) == d.EXIT_ROLLED_BACK
    assert adapter.current_version() == "v2"
    with open(d.history_file(), encoding="utf-8") as f:
        assert [line.split("\t")[1] for line in f.read().splitlines()] == [
            "deploy",
            "deploy",
            "rollback",
        ]


# --- Adapter-specific ----------------------------------------------------------------


def test_local_rollback_without_backup(tmp_path: Path) -> None:
    with pytest.raises(AdapterError):
        make_local(tmp_path, AdapterHealth()).rollback()


def test_artifact_missing_release_is_not_applied(tmp_path: Path) -> None:
    http = AdapterHealth()
    adapter = make_artifact(tmp_path, http)
    http.adapter = adapter
    cfg = d.VerifyConfig(retries=0, delay=0, timeout=1)
    assert d.deploy("v7", "http://target", cfg, adapter=adapter) == d.EXIT_DEPLOY_ERROR
    assert adapter.current_version() == "v1"


def test_artifact_current_is_symlink_and_releases_survive(tmp_path: Path) -> None:
    adapter = make_artifact(tmp_path, AdapterHealth())
    adapter.deploy("v3")
    if os.name != "nt":
        assert adapter.current.is_symlink()
        assert os.readlink(adapter.current) == "v3"
    assert adapter.current_version() == "v3"
    assert (adapter.current / "VERSION").read_bytes() == (
        adapter.release("v3") / "VERSION"
    ).read_bytes()
    adapter.rollback()
    assert all((adapter.root / v / "VERSION").exists() for v in ("v1", "v2", "v3"))


def test_artifact_package_refuses_duplicates(tmp_path: Path) -> None:
    adapter = make_artifact(tmp_path, AdapterHealth())
    with pytest.raises(AdapterError):
        adapter.package("v2")


def test_artifact_windows_junction_then_copy_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Runner:
        def __init__(self, code: int) -> None:
            self.code = code
            self.calls: List[List[str]] = []

        def run(self, args: Sequence[str]) -> CommandResult:
            self.calls.append(list(args))
            return CommandResult(self.code)

    def no_symlinks(*args: object, **kwargs: object) -> None:
        raise OSError("symlinks not permitted")

    failing = Runner(1)
    adapter = ArtifactDirectoryAdapter(
        verifier(AdapterHealth()), root=tmp_path / "a", runner=failing, windows=True
    )
    adapter.package("v1")
    monkeypatch.setattr(os, "symlink", no_symlinks)
    adapter.deploy("v1")
    assert failing.calls[0][:4] == ["cmd", "/c", "mklink", "/J"]
    assert (adapter.current / "VERSION").read_text() == "v1"  # copied fallback
    assert not adapter.current.is_symlink()


def test_sample_app_reads_artifact_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from sample_app.main import app

    adapter = make_artifact(tmp_path, AdapterHealth())
    adapter.deploy("v3")
    monkeypatch.setenv("ARTIFACT_ROOT", str(adapter.root))
    assert TestClient(app).get("/health").json() == {"status": "UP", "version": "v3"}


def test_make_adapter_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    assert d.make_adapter("local", "http://x").name == "local"
    monkeypatch.setenv("DEPLOY_ADAPTER", "artifact")
    assert d.make_adapter(None, "http://x").name == "artifact"
    with pytest.raises(d.ScriptError):
        d.make_adapter("ftp", "http://x")


# --- IIS (fake runner; no IIS needed) ---------------------------------------------------


class FakeIIS:
    """Records PowerShell commands and keeps a fake site physicalPath."""

    def __init__(self, path: str = r"C:\inetpub\staging\releases\v1") -> None:
        self.path = path
        self.commands: List[str] = []
        self.existing = {r"C:\inetpub\staging\releases\v1", r"C:\inetpub\staging\releases\v2"}
        self.fail_on: str = ""

    def run(self, args: Sequence[str]) -> CommandResult:
        assert args[0] == "powershell.exe" and "-NonInteractive" in args
        script = args[-1]
        self.commands.append(script)
        if self.fail_on and self.fail_on in script:
            return CommandResult(1, "", "Access is denied.")
        if "Set-ItemProperty" in script:
            target = script.split("-Value '")[1].rstrip("'")
            if target not in self.existing:
                return CommandResult(1, "", f"release directory not found: {target}")
            self.path = target
            return CommandResult(0)
        if ".physicalPath" in script:
            return CommandResult(0, self.path + "\r\n")
        return CommandResult(0)


@pytest.fixture
def iis(tmp_path: Path) -> tuple:
    fake = FakeIIS()
    http = AdapterHealth()
    adapter = IISStagingAdapter(
        verifier(http),
        site="BitsStaging",
        app_pool="BitsPool",
        state_file=str(tmp_path / "iis_state.txt"),
        runner=fake,
    )
    http.adapter = adapter
    return adapter, fake


def test_iis_deploy_repoints_site_and_recycles_pool(iis: tuple) -> None:
    adapter, fake = iis
    assert adapter.current_version() == "v1"
    adapter.deploy("v2")
    assert adapter.current_version() == "v2"
    joined = "\n".join(fake.commands)
    assert (
        "Set-ItemProperty 'IIS:\\Sites\\BitsStaging' -Name physicalPath "
        "-Value 'C:\\inetpub\\staging\\releases\\v2'"
    ) in joined
    assert "Restart-WebAppPool -Name 'BitsPool'" in joined
    assert all(
        c.startswith("$ErrorActionPreference = 'Stop'; Import-Module WebAdministration")
        for c in fake.commands
    )


def test_iis_rollback_repoints_previous(iis: tuple) -> None:
    adapter, _ = iis
    adapter.deploy("v2")
    adapter.rollback()
    assert adapter.current_version() == "v1"


def test_iis_missing_release_raises(iis: tuple) -> None:
    adapter, _ = iis
    with pytest.raises(AdapterError, match="release directory not found"):
        adapter.deploy("v9")
    assert adapter.current_version() == "v1"


def test_iis_rollback_without_state(iis: tuple) -> None:
    with pytest.raises(AdapterError, match="no previous"):
        iis[0].rollback()


def test_iis_permission_error_becomes_adapter_error(iis: tuple) -> None:
    adapter, fake = iis
    fake.fail_on = "Restart-WebAppPool"
    with pytest.raises(AdapterError, match="Access is denied"):
        adapter.deploy("v2")


def test_iis_shares_exit_codes_and_verification(iis: tuple) -> None:
    adapter, fake = iis
    fake.existing.add(r"C:\inetpub\staging\releases\v3-fault-crash")
    cfg = d.VerifyConfig(retries=0, delay=0, timeout=1)
    assert d.deploy("v2", "http://target", cfg, adapter=adapter) == d.EXIT_OK
    assert d.deploy("v3-fault-crash", "http://target", cfg, adapter=adapter) == d.EXIT_ROLLED_BACK
    assert adapter.current_version() == "v2"


@pytest.mark.parametrize("bad", ["Site'; Remove-Item C:\\ -Recurse; '", "a" * 65, "x$y"])
def test_iis_rejects_unsafe_names(tmp_path: Path, bad: str) -> None:
    with pytest.raises(AdapterError):
        IISStagingAdapter(
            verifier(None), site=bad, runner=FakeIIS(), state_file=str(tmp_path / "s")
        )


def test_ps_literal_escapes_quotes() -> None:
    assert ps_literal("it's") == "'it''s'"


# --- Real IIS (manual; skipped unless RUN_IIS_TESTS=1 on a Windows host) ---------------


@pytest.mark.iis
def test_real_iis_round_trip() -> None:
    """See docs/IIS_STAGING.md. Needs IIS_SITE_NAME, IIS_RELEASES_ROOT with v1 and v2
    release folders, and IIS_STAGING_URL serving /health."""
    import requests

    url = os.environ["IIS_STAGING_URL"]
    adapter = IISStagingAdapter(HttpVerifier(url, http=requests.Session()))
    start = adapter.current_version()
    target = "v2" if start != "v2" else "v1"
    adapter.deploy(target)
    assert adapter.verify(target).ok
    adapter.rollback()
    assert adapter.current_version() == start

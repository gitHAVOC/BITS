"""IISStagingAdapter: deploy to an IIS staging site by re-pointing its physical path.

Each release is a directory ``<IIS_RELEASES_ROOT>\\<version>`` (for example
``C:\\inetpub\\staging\\releases\\v2``) produced by the packaging step. Deploying sets the
site's ``physicalPath`` to that directory (``WebAdministration``) and recycles the app pool;
rollback re-points it to the previous physical path, which is remembered in
``IIS_STATE_FILE``. Verification is the same HTTP ``/health`` check as for every adapter,
against the staging site's URL.

Every PowerShell call goes through a ``CommandRunner``, so the adapter is unit tested with a
fake runner that records the commands (no IIS needed). Values are validated and passed as
single-quoted PowerShell literals. Manual verification on a Windows host:
docs/IIS_STAGING.md.
"""

from __future__ import annotations

import os
import re
from pathlib import PureWindowsPath
from typing import List, Optional

from scripts.adapters.base import (
    AdapterError,
    CommandRunner,
    HttpVerifier,
    SubprocessRunner,
    VerificationResult,
    require_ok,
    validate_version,
)

SAFE_NAME = re.compile(r"^[A-Za-z0-9 ._-]{1,64}$")


def ps_literal(value: str) -> str:
    """PowerShell single-quoted literal (a quote is escaped by doubling it)."""
    return "'" + value.replace("'", "''") + "'"


class IISStagingAdapter:
    name = "iis"

    def __init__(
        self,
        verifier: HttpVerifier,
        site: Optional[str] = None,
        app_pool: Optional[str] = None,
        releases_root: Optional[str] = None,
        state_file: Optional[str] = None,
        runner: Optional[CommandRunner] = None,
    ) -> None:
        self.verifier = verifier
        self.site = site or os.environ.get("IIS_SITE_NAME", "BitsStaging")
        self.app_pool = app_pool if app_pool is not None else os.environ.get("IIS_APP_POOL", "")
        self.releases_root = PureWindowsPath(
            releases_root or os.environ.get("IIS_RELEASES_ROOT", r"C:\inetpub\staging\releases")
        )
        self.state_file = state_file or os.environ.get(
            "IIS_STATE_FILE", "data/iis_previous_path.txt"
        )
        self.runner = runner or SubprocessRunner()
        for label, value in (("site", self.site), ("app pool", self.app_pool)):
            if value and not SAFE_NAME.match(value):
                raise AdapterError(f"unsafe IIS {label} name {value!r}")

    # --- PowerShell -------------------------------------------------------------------

    def _powershell(self, script: str, what: str) -> str:
        args: List[str] = [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            f"$ErrorActionPreference = 'Stop'; Import-Module WebAdministration; {script}",
        ]
        return require_ok(self.runner.run(args), what).strip()

    @property
    def _site_path(self) -> str:
        return ps_literal(f"IIS:\\Sites\\{self.site}")

    def physical_path(self) -> str:
        return self._powershell(f"(Get-Item {self._site_path}).physicalPath", "read site path")

    def _set_physical_path(self, path: str) -> None:
        self._powershell(
            f"if (-not (Test-Path -LiteralPath {ps_literal(path)})) "
            f"{{ throw 'release directory not found: {path}' }}; "
            f"Set-ItemProperty {self._site_path} -Name physicalPath -Value {ps_literal(path)}",
            f"point site {self.site} at {path}",
        )
        if self.app_pool:
            self._powershell(
                f"Restart-WebAppPool -Name {ps_literal(self.app_pool)}",
                f"recycle app pool {self.app_pool}",
            )

    # --- adapter interface --------------------------------------------------------------

    def current_version(self) -> str:
        return PureWindowsPath(self.physical_path()).name or "v1"

    def deploy(self, version: str) -> None:
        target = str(self.releases_root / validate_version(version))
        previous = self.physical_path()
        self._set_physical_path(target)
        os.makedirs(os.path.dirname(self.state_file) or ".", exist_ok=True)
        with open(self.state_file, "w", encoding="utf-8") as handle:
            handle.write(previous)

    def verify(self, version: str) -> VerificationResult:
        return self.verifier.verify(version)

    def rollback(self) -> None:
        if not os.path.exists(self.state_file):
            raise AdapterError("no previous IIS physical path recorded")
        with open(self.state_file, encoding="utf-8") as handle:
            previous = handle.read().strip()
        if not previous:
            raise AdapterError("no previous IIS physical path recorded")
        current = self.physical_path()
        self._set_physical_path(previous)
        with open(self.state_file, "w", encoding="utf-8") as handle:
            handle.write(current)

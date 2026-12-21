"""ArtifactDirectoryAdapter: releases are directories, activation flips a pointer.

Layout under ``ARTIFACT_ROOT`` (default ``artifacts/``)::

    artifacts/
      v1/VERSION            one directory per packaged release
      v2/VERSION
      current -> v2         symlink (POSIX), junction (Windows) or a copied directory
      .previous             name of the release that was active before the last switch

The sample app serves the version in ``ARTIFACT_ROOT/current/VERSION`` when
``ARTIFACT_ROOT`` is set. Switching the symlink is atomic (``os.replace`` of a temporary
link). Where symlinks are not allowed (Windows without developer mode) the adapter uses a
directory junction through ``mklink /J``, and as a last resort copies the release.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Optional

from scripts.adapters.base import (
    AdapterError,
    CommandRunner,
    HttpVerifier,
    SubprocessRunner,
    VerificationResult,
    validate_version,
)

MARKER = "VERSION"


def artifact_root() -> Path:
    return Path(os.environ.get("ARTIFACT_ROOT", "artifacts"))


class ArtifactDirectoryAdapter:
    name = "artifact"

    def __init__(
        self,
        verifier: HttpVerifier,
        root: Optional[Path] = None,
        runner: Optional[CommandRunner] = None,
        windows: Optional[bool] = None,
    ) -> None:
        self.verifier = verifier
        self.root = Path(root) if root is not None else artifact_root()
        self.runner = runner or SubprocessRunner()
        self.windows = (os.name == "nt") if windows is None else windows

    # --- helpers ---------------------------------------------------------------------

    @property
    def current(self) -> Path:
        return self.root / "current"

    def release(self, version: str) -> Path:
        return self.root / validate_version(version)

    def package(self, version: str, source: Optional[Path] = None) -> Path:
        """Create ``artifacts/<version>/`` (copying ``source`` if given) with a VERSION marker."""
        target = self.release(version)
        if target.exists():
            raise AdapterError(f"artifact {version} already exists")
        if source is not None:
            shutil.copytree(source, target)
        else:
            target.mkdir(parents=True)
        (target / MARKER).write_text(version, encoding="utf-8")
        return target

    def _point_current_to(self, version: str) -> None:
        release = self.release(version)
        if self.current.is_symlink() or self.current.is_file():
            self.current.unlink()
        elif self.current.is_dir():
            # A junction or a copied directory: remove the pointer, never the release.
            if self.windows:
                os.rmdir(self.current) if self._is_junction() else shutil.rmtree(self.current)
            else:
                shutil.rmtree(self.current)
        try:
            tmp = self.root / ".current.tmp"
            if tmp.is_symlink():
                tmp.unlink()
            os.symlink(release.name, tmp, target_is_directory=True)
            os.replace(tmp, self.current)
            return
        except (OSError, NotImplementedError):
            if not self.windows:
                raise
        result = self.runner.run(["cmd", "/c", "mklink", "/J", str(self.current), str(release)])
        if result.returncode != 0:
            shutil.copytree(release, self.current)

    def _is_junction(self) -> bool:
        is_junction = getattr(os.path, "isjunction", None)  # Python 3.12+
        return bool(is_junction and is_junction(self.current))

    def _previous(self) -> Optional[str]:
        marker = self.root / ".previous"
        return marker.read_text(encoding="utf-8").strip() if marker.exists() else None

    # --- adapter interface ------------------------------------------------------------

    def current_version(self) -> str:
        marker = self.current / MARKER
        return marker.read_text(encoding="utf-8").strip() if marker.exists() else "v1"

    def deploy(self, version: str) -> None:
        release = self.release(version)
        if not (release / MARKER).exists():
            raise AdapterError(f"artifact {version} not found under {self.root}")
        previous = self.current_version() if (self.current / MARKER).exists() else None
        self._point_current_to(version)
        if previous is not None:
            (self.root / ".previous").write_text(previous, encoding="utf-8")

    def verify(self, version: str) -> VerificationResult:
        return self.verifier.verify(version)

    def rollback(self) -> None:
        previous = self._previous()
        if previous is None or not (self.release(previous) / MARKER).exists():
            raise AdapterError("no previous artifact to roll back to")
        current = self.current_version()
        self._point_current_to(previous)
        (self.root / ".previous").write_text(current, encoding="utf-8")

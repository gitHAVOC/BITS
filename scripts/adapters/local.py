"""LocalVersionFileAdapter: the original v1.1 simulation behind the adapter interface.

The deployed version is the content of ``VERSION_FILE``; the previous one is kept in
``BACKUP_FILE``. The sample app reads ``VERSION_FILE`` on every request.
"""

from __future__ import annotations

import os
from typing import Optional

from scripts.adapters.base import AdapterError, HttpVerifier, VerificationResult, validate_version

DEFAULT_VERSION = "v1"


def version_file() -> str:
    return os.environ.get("VERSION_FILE", "data/current_version.txt")


def backup_file() -> str:
    return os.environ.get("BACKUP_FILE", "data/previous_version.txt")


def write_file(path: str, value: str) -> None:
    """Atomic write: readers see the old or the new value, never a partial file."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as file:
        file.write(value)
    os.replace(tmp, path)


def read_file(path: str, default: Optional[str] = None) -> Optional[str]:
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as file:
        return file.read().strip()


class LocalVersionFileAdapter:
    name = "local"

    def __init__(self, verifier: HttpVerifier) -> None:
        self.verifier = verifier

    def current_version(self) -> str:
        return read_file(version_file(), DEFAULT_VERSION) or DEFAULT_VERSION

    def deploy(self, version: str) -> None:
        validate_version(version)
        write_file(backup_file(), self.current_version())
        write_file(version_file(), version)

    def verify(self, version: str) -> VerificationResult:
        return self.verifier.verify(version)

    def rollback(self) -> None:
        previous = read_file(backup_file())
        if previous is None:
            raise AdapterError("no previous version backup is available")
        write_file(version_file(), previous)

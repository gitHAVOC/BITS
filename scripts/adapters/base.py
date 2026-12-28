"""Adapter protocol and shared pieces (HTTP verification, command execution)."""

from __future__ import annotations

import re
import subprocess
import time
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional, Protocol, Sequence

VERSION_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class AdapterError(Exception):
    """The adapter could not perform the action (nothing or only part was changed)."""


def validate_version(version: str) -> str:
    """Versions become directory names, symlink targets and PowerShell arguments."""
    if not VERSION_PATTERN.match(version):
        raise AdapterError(f"invalid version name {version!r} (letters, digits, '.', '_', '-')")
    return version


@dataclass
class VerificationResult:
    ok: bool
    reason: str


class DeploymentAdapter(Protocol):
    name: str

    def current_version(self) -> str: ...

    def deploy(self, version: str) -> None: ...

    def verify(self, version: str) -> VerificationResult: ...

    def rollback(self) -> None: ...


@dataclass
class HttpVerifier:
    """GET <url>/health until status is UP and the version matches, with backoff."""

    url: str
    retries: int = 3
    delay: float = 0.5
    timeout: float = 5.0
    http: Any = None
    sleep: Callable[[float], None] = time.sleep

    functional: bool = False

    def check_once(self, expected: str) -> VerificationResult:
        try:
            response = self.http.get(f"{self.url.rstrip('/')}/health", timeout=self.timeout)
        except Exception as exc:
            return VerificationResult(False, f"health endpoint unreachable: {type(exc).__name__}")
        if response.status_code != 200:
            return VerificationResult(
                False, f"health endpoint returned HTTP {response.status_code}"
            )
        try:
            body = response.json()
        except ValueError:
            return VerificationResult(False, "health endpoint returned non-JSON")
        if body.get("status") != "UP":
            return VerificationResult(False, f"status is {body.get('status')!r}, expected 'UP'")
        if body.get("version") != expected:
            return VerificationResult(
                False, f"version is {body.get('version')!r}, expected {expected!r}"
            )
        if self.functional:
            try:
                base = self.url.rstrip("/")
                page = self.http.get(base + "/store", timeout=self.timeout)
                quote = self.http.get(base + "/quote?quantity=2", timeout=self.timeout)
                if (
                    page.status_code != 200
                    or "Order calculator" not in page.text
                    or quote.status_code != 200
                    or quote.json() != {"version": expected, "paise": 25000}
                ):
                    return VerificationResult(False, "storefront or quote mismatch")
            except Exception as exc:
                return VerificationResult(False, f"functional smoke failed: {type(exc).__name__}")
            return VerificationResult(True, f"status UP, version {expected}, order quote passed")
        return VerificationResult(True, f"status UP, version {expected}")

    def verify(self, expected: str) -> VerificationResult:
        attempts = max(1, self.retries + 1)
        result = VerificationResult(False, "not attempted")
        for attempt in range(1, attempts + 1):
            result = self.check_once(expected)
            if result.ok:
                return result
            if attempt < attempts:
                self.sleep(self.delay * (2 ** (attempt - 1)))
        return VerificationResult(False, f"{result.reason} (after {attempts} attempts)")


@dataclass
class CommandResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class CommandRunner(Protocol):
    def run(self, args: Sequence[str]) -> CommandResult: ...


@dataclass
class SubprocessRunner:
    """Runs a command without a shell (arguments are never re-parsed)."""

    timeout: float = 120.0
    history: List[List[str]] = field(default_factory=list)

    def run(self, args: Sequence[str]) -> CommandResult:
        self.history.append(list(args))
        try:
            done = subprocess.run(list(args), text=True, capture_output=True, timeout=self.timeout)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return CommandResult(127, "", str(exc))
        return CommandResult(done.returncode, done.stdout, done.stderr)


def require_ok(result: CommandResult, what: str) -> str:
    if result.returncode != 0:
        detail = (result.stderr or result.stdout).strip().splitlines()
        raise AdapterError(
            f"{what} failed: {detail[-1] if detail else f'exit {result.returncode}'}"
        )
    return result.stdout


def optional(value: Optional[str], default: str) -> str:
    return value if value else default

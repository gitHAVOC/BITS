"""Deployment, post-deployment verification and automatic rollback.

Exit codes (deploy):   0 deployed and verified
                       1 verification failed, rollback succeeded (previous version verified)
                       2 verification failed and rollback also failed
                       3 refused: the deployment gate is closed (see --change-id)
Exit codes (rollback): 0 previous version restored and verified, 2 rollback failed
Exit codes (verify):   0 target reports UP and the expected version, 1 it does not

With ``--change-id`` the deploy first asks the framework's gate. If the gate is closed the
deploy is refused (exit 3) unless ``--force --reason "..."`` is given, which records a loud
GATE_OVERRIDDEN audit event before deploying. The gate fails closed: if the API cannot be
reached, the deploy is refused.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import ApiClient, ScriptError, framework_url, new_http

EXIT_OK, EXIT_ROLLED_BACK, EXIT_ROLLBACK_FAILED, EXIT_GATE_DENIED = 0, 1, 2, 3
DEFAULT_VERSION = "v1"
HISTORY_LIMIT_DEFAULT = 100


def version_file() -> str:
    return os.environ.get("VERSION_FILE", "data/current_version.txt")


def backup_file() -> str:
    return os.environ.get("BACKUP_FILE", "data/previous_version.txt")


def history_file() -> str:
    return os.environ.get("VERSION_HISTORY_FILE", "data/version_history.txt")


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


def append_history(action: str, from_version: str, to_version: str, result: str) -> None:
    """Bounded, append-style log of deploys and rollbacks (newest last)."""
    limit = int(os.environ.get("VERSION_HISTORY_LIMIT", HISTORY_LIMIT_DEFAULT))
    path = history_file()
    lines: List[str] = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            lines = [line.rstrip("\n") for line in file if line.strip()]
    stamp = datetime.now(timezone.utc).isoformat()
    lines.append(f"{stamp}\t{action}\t{from_version}->{to_version}\t{result}")
    write_file(path, "\n".join(lines[-limit:]) + "\n")


@dataclass
class VerifyConfig:
    retries: int = 3
    delay: float = 0.5
    timeout: float = 5.0

    @classmethod
    def from_env(cls) -> VerifyConfig:
        return cls(
            retries=int(os.environ.get("VERIFY_RETRIES", cls.retries)),
            delay=float(os.environ.get("VERIFY_BACKOFF", cls.delay)),
            timeout=float(os.environ.get("VERIFY_TIMEOUT", cls.timeout)),
        )


def check_once(http: Any, url: str, expected: str, timeout: float) -> Tuple[bool, str]:
    try:
        response = http.get(f"{url.rstrip('/')}/health", timeout=timeout)
    except Exception as exc:
        return False, f"health endpoint unreachable: {type(exc).__name__}"
    if response.status_code != 200:
        return False, f"health endpoint returned HTTP {response.status_code}"
    try:
        body = response.json()
    except ValueError:
        return False, "health endpoint returned non-JSON"
    if body.get("status") != "UP":
        return False, f"status is {body.get('status')!r}, expected 'UP'"
    if body.get("version") != expected:
        return False, f"version is {body.get('version')!r}, expected {expected!r}"
    return True, f"status UP, version {expected}"


def verify(
    url: str,
    expected: str,
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Tuple[bool, str]:
    """Retry with exponential backoff; a service may need a moment to come up."""
    cfg = config or VerifyConfig.from_env()
    client = http if http is not None else new_http()
    reason = "not attempted"
    attempts = max(1, cfg.retries + 1)
    for attempt in range(1, attempts + 1):
        ok, reason = check_once(client, url, expected, cfg.timeout)
        if ok:
            return True, reason
        if attempt < attempts:
            sleep(cfg.delay * (2 ** (attempt - 1)))
    return False, f"{reason} (after {attempts} attempts)"


def rollback(
    url: Optional[str],
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    previous = read_file(backup_file())
    current = read_file(version_file(), DEFAULT_VERSION) or DEFAULT_VERSION
    if previous is None:
        print("Rollback failed: no previous version backup is available")
        append_history("rollback", current, "?", "FAILED: no backup")
        return EXIT_ROLLBACK_FAILED
    write_file(version_file(), previous)
    print(f"Restored previous version: {previous}")
    if url:
        ok, reason = verify(url, previous, config, http, sleep)
        if not ok:
            print(f"Rollback verification failed: {reason}")
            append_history("rollback", current, previous, f"FAILED: {reason}")
            return EXIT_ROLLBACK_FAILED
        print(f"Rollback verified: {reason}")
    append_history("rollback", current, previous, "SUCCESS")
    return EXIT_OK


def deploy(
    version: str,
    url: str,
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    skip_verify: bool = False,
) -> int:
    previous = read_file(version_file(), DEFAULT_VERSION) or DEFAULT_VERSION
    write_file(backup_file(), previous)
    write_file(version_file(), version)
    if skip_verify:
        # Baseline behaviour for Experiments A and B: no verification, no rollback.
        print(f"Deployed {version} (previous {previous}); verification skipped")
        append_history("deploy", previous, version, "UNVERIFIED")
        return EXIT_OK
    print(f"Deployed {version} (previous {previous}); verifying {url}/health")
    ok, reason = verify(url, version, config, http, sleep)
    if ok:
        print(f"Deployment successful: {version} ({reason})")
        append_history("deploy", previous, version, "SUCCESS")
        return EXIT_OK
    print(f"Deployment verification failed: {reason}. Initiating rollback...")
    append_history("deploy", previous, version, f"VERIFICATION_FAILED: {reason}")
    if rollback(url, config, http, sleep) == EXIT_OK:
        return EXIT_ROLLED_BACK
    return EXIT_ROLLBACK_FAILED


def check_gate(
    change_id: int, api: ApiClient, force: bool = False, reason: Optional[str] = None
) -> Optional[int]:
    """Return None if deployment may proceed, else the exit code to stop with."""
    try:
        gate = api.get(f"/api/changes/{change_id}/gate")
    except ScriptError as exc:
        print(f"Deployment refused: cannot evaluate gate for change {change_id}: {exc}")
        return EXIT_GATE_DENIED
    if gate["allowed"]:
        print(f"Gate open for change {change_id} ({gate['risk_level']})")
        return None
    reasons = "; ".join(gate["reasons"])
    if not force:
        print(f"Deployment refused: gate closed for change {change_id}: {reasons}")
        return EXIT_GATE_DENIED
    actor = os.environ.get("DEPLOY_ACTOR") or getpass.getuser()
    try:
        api.post(f"/api/changes/{change_id}/gate-overrides", {"actor": actor, "reason": reason})
    except ScriptError as exc:
        print(f"Deployment refused: override could not be recorded: {exc}")
        return EXIT_GATE_DENIED
    print(
        f"WARNING: GATE OVERRIDDEN by {actor} for change {change_id} ({reasons}). Reason: {reason}"
    )
    return None


def parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deployment & Rollback Controller")
    parser.add_argument("action", choices=["deploy", "rollback", "verify"])
    parser.add_argument(
        "--version",
        default=None,
        help="version to deploy (default v2) or verify (default: current)",
    )
    parser.add_argument("--url", default=os.environ.get("SAMPLE_APP_URL", "http://127.0.0.1:9000"))
    parser.add_argument("--change-id", type=int, help="check this change's deployment gate first")
    parser.add_argument(
        "--force",
        action="store_true",
        help="deploy even if the gate is closed (requires --reason; audited)",
    )
    parser.add_argument("--reason", help="justification for --force")
    parser.add_argument("--api-url", help="framework base URL (overrides FRAMEWORK_URL)")
    parser.add_argument(
        "--skip-verify",
        action="store_true",
        help="baseline only (Experiments A/B): deploy without verification or rollback",
    )
    parser.add_argument("--retries", type=int, help="verification retries (VERIFY_RETRIES)")
    parser.add_argument("--backoff", type=float, help="first retry delay, s (VERIFY_BACKOFF)")
    parser.add_argument("--timeout", type=float, help="per-request timeout, s (VERIFY_TIMEOUT)")
    args = parser.parse_args(argv)
    if args.force and not (args.reason or "").strip():
        parser.error("--force requires --reason")
    if args.force and args.change_id is None:
        parser.error("--force only makes sense with --change-id")
    return args


def main(argv: Optional[Sequence[str]] = None, http: Any = None) -> int:
    args = parse_args(argv)
    cfg = VerifyConfig.from_env()
    if args.retries is not None:
        cfg.retries = args.retries
    if args.backoff is not None:
        cfg.delay = args.backoff
    if args.timeout is not None:
        cfg.timeout = args.timeout
    if args.action == "deploy":
        if args.change_id is not None:
            api = ApiClient(framework_url(args.api_url), http)
            stop = check_gate(args.change_id, api, args.force, args.reason)
            if stop is not None:
                return stop
        else:
            print("Note: no --change-id given, deployment gate not checked")
        return deploy(args.version or "v2", args.url, cfg, skip_verify=args.skip_verify)
    if args.action == "verify":
        expected = args.version or read_file(version_file(), DEFAULT_VERSION) or DEFAULT_VERSION
        ok, reason = verify(args.url, expected, cfg)
        print(f"Verification {'passed' if ok else 'failed'}: {reason}")
        return EXIT_OK if ok else 1
    return rollback(args.url, cfg)


if __name__ == "__main__":
    sys.exit(main())

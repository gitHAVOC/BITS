"""Deployment, post-deployment verification and automatic rollback.

Exit codes (deploy):   0 deployed and verified
                       1 verification failed, rollback succeeded (previous version verified)
                       2 verification failed and rollback also failed
                       3 refused: the deployment gate is closed (see --change-id)
                       4 the adapter could not apply the deployment (nothing was switched)
Exit codes (rollback): 0 previous version restored and verified, 2 rollback failed
Exit codes (verify):   0 target reports UP and the expected version, 1 it does not
Exit codes (package):  0 artifact created, 4 it could not be created (artifact adapter)

With ``--change-id`` the deploy first asks the framework's gate. If the gate is closed the
deploy is refused (exit 3) unless ``--force --reason "..."`` is given, which records a loud
GATE_OVERRIDDEN audit event before deploying. The gate fails closed: if the API cannot be
reached, the deploy is refused.

How a version is activated is the adapter's job (``--adapter`` or ``DEPLOY_ADAPTER``):
``local`` (version file, default), ``artifact`` (versioned directories + ``current``
pointer) or ``iis`` (IIS staging site physical path). Retries, exit codes, the version
history and the gate are the same for every adapter.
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
from scripts.adapters import (
    AdapterError,
    DeploymentAdapter,
    HttpVerifier,
)
from scripts.adapters.local import (
    DEFAULT_VERSION,
    LocalVersionFileAdapter,
    backup_file,
    read_file,
    version_file,
    write_file,
)

EXIT_OK, EXIT_ROLLED_BACK, EXIT_ROLLBACK_FAILED, EXIT_GATE_DENIED, EXIT_DEPLOY_ERROR = (
    0,
    1,
    2,
    3,
    4,
)
ADAPTERS = ("local", "artifact", "iis")
HISTORY_LIMIT_DEFAULT = 100

__all__ = [
    "DEFAULT_VERSION",
    "backup_file",
    "deploy",
    "read_file",
    "rollback",
    "verify",
    "version_file",
    "write_file",
]


def history_file() -> str:
    return os.environ.get("VERSION_HISTORY_FILE", "data/version_history.txt")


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


def make_verifier(
    url: str,
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> HttpVerifier:
    cfg = config or VerifyConfig.from_env()
    return HttpVerifier(
        url,
        cfg.retries,
        cfg.delay,
        cfg.timeout,
        http if http is not None else new_http(),
        sleep,
        functional=http is None,
    )


def make_adapter(
    name: Optional[str],
    url: str,
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> DeploymentAdapter:
    chosen = (name or os.environ.get("DEPLOY_ADAPTER") or "local").lower()
    verifier = make_verifier(url, config, http, sleep)
    if chosen == "local":
        return LocalVersionFileAdapter(verifier)
    if chosen == "artifact":
        from scripts.adapters.artifact import ArtifactDirectoryAdapter

        return ArtifactDirectoryAdapter(verifier)
    if chosen == "iis":
        from scripts.adapters.iis import IISStagingAdapter

        return IISStagingAdapter(verifier)
    raise ScriptError(f"unknown adapter {chosen!r}; use one of {', '.join(ADAPTERS)}")


def check_once(http: Any, url: str, expected: str, timeout: float) -> Tuple[bool, str]:
    """One /health probe, no retries (used by the benchmark's independent oracle)."""
    result = HttpVerifier(url, retries=0, timeout=timeout, http=http).check_once(expected)
    return result.ok, result.reason


def verify(
    url: str,
    expected: str,
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Tuple[bool, str]:
    """Retry with exponential backoff; a service may need a moment to come up."""
    result = make_verifier(url, config, http, sleep).verify(expected)
    return result.ok, result.reason


def rollback(
    url: Optional[str],
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    adapter: Optional[DeploymentAdapter] = None,
) -> int:
    target = adapter or make_adapter(None, url or "", config, http, sleep)
    current = target.current_version()
    try:
        target.rollback()
    except AdapterError as exc:
        print(f"Rollback failed: {exc}")
        append_history("rollback", current, "?", f"FAILED: {exc}")
        return EXIT_ROLLBACK_FAILED
    previous = target.current_version()
    print(f"Restored previous version: {previous}")
    if url:
        result = target.verify(previous)
        if not result.ok:
            print(f"Rollback verification failed: {result.reason}")
            append_history("rollback", current, previous, f"FAILED: {result.reason}")
            return EXIT_ROLLBACK_FAILED
        print(f"Rollback verified: {result.reason}")
    append_history("rollback", current, previous, "SUCCESS")
    return EXIT_OK


def deploy(
    version: str,
    url: str,
    config: Optional[VerifyConfig] = None,
    http: Any = None,
    sleep: Callable[[float], None] = time.sleep,
    skip_verify: bool = False,
    adapter: Optional[DeploymentAdapter] = None,
    timing: Optional[dict] = None,
) -> int:
    target = adapter or make_adapter(None, url, config, http, sleep)
    previous = target.current_version()
    try:
        target.deploy(version)
        activated = time.perf_counter()
    except AdapterError as exc:
        print(f"Deployment could not be applied ({target.name}): {exc}")
        append_history("deploy", previous, version, f"NOT_APPLIED: {exc}")
        return EXIT_DEPLOY_ERROR
    if skip_verify:
        # Baseline behaviour for Experiments A and B: no verification, no rollback.
        print(f"Deployed {version} (previous {previous}); verification skipped")
        append_history("deploy", previous, version, "UNVERIFIED")
        return EXIT_OK
    print(f"Deployed {version} (previous {previous}) via {target.name}; verifying {url}/health")
    result = target.verify(version)
    if timing is not None and not result.ok:
        timing["detection_ms"] = round((time.perf_counter() - activated) * 1000, 2)
    if result.ok:
        print(f"Deployment successful: {version} ({result.reason})")
        append_history("deploy", previous, version, "SUCCESS")
        return EXIT_OK
    print(f"Deployment verification failed: {result.reason}. Initiating rollback...")
    append_history("deploy", previous, version, f"VERIFICATION_FAILED: {result.reason}")
    if rollback(url, config, http, sleep, adapter=target) == EXIT_OK:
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
    parser.add_argument("action", choices=["deploy", "rollback", "verify", "package"])
    parser.add_argument(
        "--version",
        default=None,
        help="version to deploy (default v2), verify (default: current) or package",
    )
    parser.add_argument("--url", default=os.environ.get("SAMPLE_APP_URL", "http://127.0.0.1:9000"))
    parser.add_argument("--adapter", choices=ADAPTERS, help="deployment target (DEPLOY_ADAPTER)")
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
    if args.action == "package" and not args.version:
        parser.error("package requires --version")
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
    try:
        if args.action == "deploy":
            if args.change_id is not None:
                api = ApiClient(framework_url(args.api_url), http)
                stop = check_gate(args.change_id, api, args.force, args.reason)
                if stop is not None:
                    return stop
            else:
                print("Note: no --change-id given, deployment gate not checked")
            adapter = make_adapter(args.adapter, args.url, cfg) if args.adapter else None
            return deploy(
                args.version or "v2", args.url, cfg, skip_verify=args.skip_verify, adapter=adapter
            )
        if args.action == "verify":
            adapter = make_adapter(args.adapter, args.url, cfg)
            expected = args.version or adapter.current_version()
            ok, reason = verify(args.url, expected, cfg)
            print(f"Verification {'passed' if ok else 'failed'}: {reason}")
            return EXIT_OK if ok else 1
        if args.action == "package":
            from scripts.adapters.artifact import ArtifactDirectoryAdapter

            packager = ArtifactDirectoryAdapter(make_verifier(args.url, cfg))
            source = Path(__file__).resolve().parents[1] / "sample_app" / "store"
            print(f"Packaged {packager.package(args.version, source)}")
            return EXIT_OK
        adapter = make_adapter(args.adapter, args.url, cfg) if args.adapter else None
        return rollback(args.url, cfg, adapter=adapter)
    except AdapterError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_DEPLOY_ERROR
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())

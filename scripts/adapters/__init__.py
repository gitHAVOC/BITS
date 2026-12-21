"""Deployment adapters: how a version is activated, verified and rolled back.

``scripts/deploy.py`` owns the shared behaviour (retries, exit codes, version history, gate);
an adapter only knows its target. Select one with ``--adapter`` or ``DEPLOY_ADAPTER``.
"""

from __future__ import annotations

from scripts.adapters.base import (
    AdapterError,
    CommandResult,
    CommandRunner,
    DeploymentAdapter,
    HttpVerifier,
    SubprocessRunner,
    VerificationResult,
    validate_version,
)

__all__ = [
    "AdapterError",
    "CommandResult",
    "CommandRunner",
    "DeploymentAdapter",
    "HttpVerifier",
    "SubprocessRunner",
    "VerificationResult",
    "validate_version",
]

"""Sample application used as the deployment target (port 9000).

It reports the version found in ``VERSION_FILE``; the deployment adapters change that to
simulate a release.

Fault injection (for experiments and tests; the default behaviour is unchanged):

* ``FAULT_MODE`` environment variable, read on every request, or
* a deployed version whose name ends in ``-fault-<mode>`` (for example ``v2-fault-crash``),
  so a faulty release can be "deployed" and rolled back without restarting the service.

Modes:

=============  =============================================================================
bad-health     ``/health`` answers 200 with ``status: DOWN``
bad-version    ``/health`` reports a different version than the one deployed
slow           ``/health`` sleeps ``FAULT_SLOW_SECONDS`` (default 6 s) before answering,
               longer than the default verification timeout (5 s)
crash          ``/`` and ``/health`` answer HTTP 500
=============  =============================================================================
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse

FAULT_MODES = ("bad-health", "bad-version", "slow", "crash")
FAULT_MARKER = "-fault-"

app = FastAPI(title="Sample Deployment Application", version="1.1.0")


def version_file() -> str:
    return os.environ.get("VERSION_FILE", "data/current_version.txt")


def read_version() -> str:
    """The deployed version. ARTIFACT_ROOT (artifact adapter) wins over VERSION_FILE."""
    artifact_root = os.environ.get("ARTIFACT_ROOT")
    if artifact_root:
        marker = Path(artifact_root) / "current" / "VERSION"
        try:
            return marker.read_text(encoding="utf-8").strip() or "v1"
        except OSError:
            return "v1"
    try:
        with open(version_file(), encoding="utf-8") as file:
            return file.read().strip() or "v1"
    except FileNotFoundError:
        return "v1"


def active_fault(version: str) -> Optional[str]:
    env = os.environ.get("FAULT_MODE", "").strip()
    if env in FAULT_MODES:
        return env
    if FAULT_MARKER in version:
        mode = version.rsplit(FAULT_MARKER, 1)[1]
        if mode in FAULT_MODES:
            return mode
    return None


def crash() -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": "injected fault: crash"})


@app.get("/")
def home() -> object:
    version = read_version()
    if active_fault(version) == "crash":
        return crash()
    return {"application": "Sample Application", "version": version}


@app.get("/health")
def health() -> object:
    version = read_version()
    fault = active_fault(version)
    if fault == "crash":
        return crash()
    if fault == "slow":
        time.sleep(float(os.environ.get("FAULT_SLOW_SECONDS", "6")))
    if fault == "bad-health":
        return {"status": "DOWN", "version": version}
    if fault == "bad-version":
        return {"status": "UP", "version": f"{version}-unexpected"}
    return {"status": "UP", "version": version}


def storefront() -> Path:
    root = os.getenv("ARTIFACT_ROOT")
    if root and (Path(root) / "current" / "VERSION").exists():
        return Path(root) / "current"
    return Path(__file__).parent / "store"


@app.get("/store")
def store() -> FileResponse:
    return FileResponse(storefront() / "index.html")


@app.get("/quote")
def quote(quantity: int = Query(ge=1, le=100)) -> dict:
    price = json.loads((storefront() / "catalog.json").read_text(encoding="utf-8"))["unit_paise"]
    return {"paise": quantity * price, "version": read_version()}

"""Sample application used as the deployment target (port 9000).

It reports the version found in ``VERSION_FILE``; ``scripts/deploy.py`` changes that file to
simulate a release.
"""

from __future__ import annotations

import os

from fastapi import FastAPI

app = FastAPI(title="Sample Deployment Application", version="1.0.0")


def version_file() -> str:
    return os.environ.get("VERSION_FILE", "data/current_version.txt")


def read_version() -> str:
    try:
        with open(version_file(), encoding="utf-8") as file:
            return file.read().strip() or "v1"
    except FileNotFoundError:
        return "v1"


@app.get("/")
def home() -> dict:
    return {"application": "Sample Application", "version": read_version()}


@app.get("/health")
def health() -> dict:
    return {"status": "UP", "version": read_version()}

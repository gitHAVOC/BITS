"""Start and stop uvicorn services on ephemeral ports (used by the benchmark harness)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from typing import Dict, List, Optional

import httpx

from scripts._common import REPO_ROOT


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class ManagedService:
    """``with ManagedService("app.main", {"DB_PATH": ...}) as url: ...``"""

    def __init__(self, module: str, env: Dict[str, str], log_path: Optional[str] = None) -> None:
        self.module = module
        self.env = env
        self.log_path = log_path
        self.proc: Optional[subprocess.Popen] = None
        self.url = ""

    def __enter__(self) -> str:
        port = free_port()
        log = open(self.log_path, "w", encoding="utf-8") if self.log_path else subprocess.DEVNULL
        cmd: List[str] = [
            sys.executable,
            "-m",
            "uvicorn",
            f"{self.module}:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ]
        self.proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            env={**os.environ, **self.env},
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        self.url = f"http://127.0.0.1:{port}"
        deadline = time.time() + 30
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{self.module} exited during startup")
            try:
                httpx.get(self.url + "/", timeout=1)
                return self.url
            except httpx.HTTPError:
                time.sleep(0.1)
        self.__exit__()
        raise RuntimeError(f"{self.module} did not start within 30 s")

    def __exit__(self, *exc: object) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()

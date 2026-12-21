"""Background jobs that run the real CI scripts on behalf of the caller.

The test console uses this to exercise the framework exactly as Jenkins does: a job runs
``scripts/validate.py`` or ``scripts/deploy.py`` in a subprocess, pointed at this API with
the caller's own API key, so every result, approval check and audit event goes through the
same code paths and is attributed to the caller.

Jobs are **disabled by default** (``JOBS_ENABLED=true`` turns them on) because they execute
commands on the server. Commands are fixed argument lists (no shell); every user-supplied
value is a validated enum, integer or version name. One worker runs jobs one at a time,
because deployments share one target and validation runs the test suites. Job records live
in memory (the newest ``JOB_HISTORY_LIMIT``), the durable record is what the scripts write.
"""

from __future__ import annotations

import itertools
import os
import subprocess
import sys
import threading
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from queue import Queue
from typing import Any, Dict, List, Optional

from app.db import now

REPO_ROOT = Path(__file__).resolve().parent.parent
JOB_KINDS = ("validate", "deploy", "rollback", "verify")
OUTPUT_LIMIT = 50_000
JOB_HISTORY_LIMIT = 200

EXIT_MEANINGS: Dict[str, Dict[int, str]] = {
    "validate": {0: "all checks passed", 1: "a check failed", 2: "usage or API error"},
    "deploy": {
        0: "deployed and verified",
        1: "verification failed, rolled back",
        2: "verification failed and rollback failed",
        3: "refused by the deployment gate",
        4: "not applied by the adapter",
    },
    "rollback": {0: "previous version restored and verified", 2: "rollback failed"},
    "verify": {0: "healthy on the expected version", 1: "verification failed"},
}


def jobs_enabled() -> bool:
    return os.environ.get("JOBS_ENABLED", "false").strip().lower() in ("1", "true", "yes", "on")


def sample_app_url() -> str:
    return os.environ.get("SAMPLE_APP_URL", "http://127.0.0.1:9000")


@dataclass
class Job:
    id: int
    kind: str
    change_id: Optional[int]
    params: Dict[str, Any]
    command: List[str]
    actor: str
    status: str = "queued"  # queued, running, succeeded, failed
    exit_code: Optional[int] = None
    meaning: Optional[str] = None
    output: str = ""
    created_at: str = field(default_factory=now)
    started_at: Optional[str] = None
    finished_at: Optional[str] = None

    def public(self, with_output: bool = True) -> Dict[str, Any]:
        data = asdict(self)
        if not with_output:
            data.pop("output")
        return data


def build_command(kind: str, params: Dict[str, Any], api_url: str) -> List[str]:
    """Fixed argument lists; params were validated by the request model."""
    py = sys.executable
    if kind == "validate":
        cmd = [
            py,
            "scripts/validate.py",
            "--change-id",
            str(params["change_id"]),
            "--mode",
            params.get("mode") or "risk-based",
            "--api-url",
            api_url,
        ]
        for check in params.get("inject_failure") or []:
            cmd += ["--inject-failure", check]
        return cmd
    adapter = params.get("adapter") or "local"
    if kind == "deploy":
        cmd = [
            py,
            "scripts/deploy.py",
            "deploy",
            "--version",
            params["version"],
            "--url",
            sample_app_url(),
            "--adapter",
            adapter,
            "--api-url",
            api_url,
        ]
        if params.get("change_id") is not None:
            cmd += ["--change-id", str(params["change_id"])]
        if params.get("force"):
            cmd += ["--force", "--reason", params["reason"]]
        return cmd
    if kind == "rollback":
        return [
            py,
            "scripts/deploy.py",
            "rollback",
            "--url",
            sample_app_url(),
            "--adapter",
            adapter,
        ]
    if kind == "verify":
        cmd = [py, "scripts/deploy.py", "verify", "--url", sample_app_url(), "--adapter", adapter]
        if params.get("version"):
            cmd += ["--version", params["version"]]
        return cmd
    raise ValueError(f"unknown job kind {kind!r}")


class JobManager:
    def __init__(self) -> None:
        self._jobs: OrderedDict[int, Job] = OrderedDict()
        self._env: Dict[int, Dict[str, str]] = {}
        self._ids = itertools.count(1)
        self._queue: Queue[int] = Queue()
        self._lock = threading.Lock()
        self._worker: Optional[threading.Thread] = None

    def submit(
        self, kind: str, params: Dict[str, Any], api_url: str, actor: str, api_key: Optional[str]
    ) -> Job:
        command = build_command(kind, params, api_url)
        env = {k: v for k, v in os.environ.items() if k != "INJECT_FAILURE"}
        env["FRAMEWORK_URL"] = api_url
        env["DEPLOY_ACTOR"] = actor
        env.pop("FRAMEWORK_API_KEY", None)
        if api_key:
            env["FRAMEWORK_API_KEY"] = api_key  # held only until the job finishes
        with self._lock:
            job = Job(next(self._ids), kind, params.get("change_id"), params, command[1:], actor)
            self._jobs[job.id] = job
            self._env[job.id] = env
            while len(self._jobs) > JOB_HISTORY_LIMIT:
                old_id, old = next(iter(self._jobs.items()))
                if old.status in ("queued", "running"):
                    break
                self._jobs.pop(old_id)
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(
                    target=self._run_forever, daemon=True, name="job-worker"
                )
                self._worker.start()
        self._queue.put(job.id)
        return job

    def _run_forever(self) -> None:
        while True:
            job_id = self._queue.get()
            job = self._jobs.get(job_id)
            env = self._env.pop(job_id, None)
            if job is not None and env is not None:
                self._run(job, env)
            self._queue.task_done()

    def _run(self, job: Job, env: Dict[str, str]) -> None:
        job.status, job.started_at = "running", now()
        timeout = float(os.environ.get("JOB_TIMEOUT", "900"))
        try:
            proc = subprocess.Popen(
                [sys.executable, *job.command],
                cwd=str(REPO_ROOT),
                env=env,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            assert proc.stdout is not None
            for line in proc.stdout:  # stream so the console can show progress
                if len(job.output) < OUTPUT_LIMIT:
                    job.output += line
            proc.wait(timeout=timeout)
            job.exit_code = proc.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            job.output += f"\njob error: {exc}\n"
            job.exit_code = -1
        job.meaning = EXIT_MEANINGS.get(job.kind, {}).get(job.exit_code, "unexpected exit")
        job.status = "succeeded" if job.exit_code == 0 else "failed"
        job.finished_at = now()

    def get(self, job_id: int) -> Optional[Job]:
        return self._jobs.get(job_id)

    def list(self, change_id: Optional[int] = None, limit: int = 50) -> List[Job]:
        jobs = [
            j
            for j in reversed(self._jobs.values())
            if change_id is None or j.change_id == change_id
        ]
        return jobs[:limit]

    def wait_idle(self, timeout: float = 60.0) -> None:
        """Test helper: block until every queued job has finished."""
        import time

        deadline = time.time() + timeout
        while time.time() < deadline:
            if all(j.status not in ("queued", "running") for j in self._jobs.values()):
                return
            time.sleep(0.05)
        raise TimeoutError("jobs did not finish")


manager = JobManager()

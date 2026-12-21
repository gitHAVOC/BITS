"""Run the framework in one container (used by Render, see render.yaml).

Starts the sample application (the deployment target) on 127.0.0.1:$SAMPLE_APP_PORT inside
the container, then the framework API on 0.0.0.0:$PORT in the foreground. Jobs started by
the API call the API back on 127.0.0.1 and deploy to the in-container sample app, exactly as
on a developer machine.
"""

from __future__ import annotations

import os
import subprocess
import sys


def main() -> int:
    port = os.environ.get("PORT", "8000")
    sample_port = os.environ.get("SAMPLE_APP_PORT", "9000")
    env = dict(os.environ)
    env.setdefault("SAMPLE_APP_URL", f"http://127.0.0.1:{sample_port}")
    env.setdefault("JOBS_API_URL", f"http://127.0.0.1:{port}")
    sample = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "sample_app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            sample_port,
            "--log-level",
            "warning",
        ],
        env=env,
    )
    try:
        return subprocess.call(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "0.0.0.0",
                "--port",
                port,
                "--proxy-headers",
                "--forwarded-allow-ips",
                "*",
            ],
            env=env,
        )
    finally:
        sample.terminate()


if __name__ == "__main__":
    sys.exit(main())

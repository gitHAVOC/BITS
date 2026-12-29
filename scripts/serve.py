"""Run the framework in one container (Railway and Render).

Starts the sample application (the deployment target) on 127.0.0.1:$SAMPLE_APP_PORT inside
the container, then the framework API on 0.0.0.0:$PORT in the foreground. Jobs started by
the API call the API back on 127.0.0.1 and deploy to the in-container sample app, exactly as
on a developer machine.
"""

from __future__ import annotations

import os
import subprocess
import sys


def configure_storage() -> None:
    """Use the attached Railway volume and drop startup privileges before serving."""
    if not os.getenv("RAILWAY_VOLUME_MOUNT_PATH"):
        if os.getenv("BITS_REQUIRE_VOLUME") == "1":
            raise RuntimeError("Missing Railway volume. Refusing to start with empty storage.")
        return
    if os.environ["RAILWAY_VOLUME_MOUNT_PATH"] != "/data" or not os.path.ismount("/data"):
        raise RuntimeError("Expected the Railway volume mounted at /data")
    root = "/data/bits"
    os.makedirs(root, mode=0o700, exist_ok=True)
    if os.geteuid() == 0:
        os.chown(root, 10001, 10001, follow_symlinks=False)
        os.setgroups([])
        os.setgid(10001)
        os.setuid(10001)
    for key, filename in {
        "DB_PATH": "framework.db",
        "VERSION_FILE": "current_version.txt",
        "BACKUP_FILE": "previous_version.txt",
        "VERSION_HISTORY_FILE": "version_history.txt",
    }.items():
        os.environ[key] = os.path.join(root, filename)
    print("Using Railway volume at /data/bits", flush=True)


def main() -> int:
    configure_storage()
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

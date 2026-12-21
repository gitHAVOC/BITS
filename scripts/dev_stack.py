"""Start the backend stack for the test console: framework API (:8000) + sample app (:9000).

    python scripts/dev_stack.py                  # auth off, jobs on (local testing)
    python scripts/dev_stack.py --auth           # auth on: create keys with manage_keys.py

Then open http://127.0.0.1:8000/console (after `npm run build` in frontend/) or run
`npm run dev` in frontend/ and open http://127.0.0.1:5173. Ctrl-C stops both services.
Jobs execute validate.py and deploy.py on this machine; never expose this stack publicly.
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional, Sequence

import httpx

REPO = Path(__file__).resolve().parent.parent
DEFAULT_CORS = "https://githavoc.github.io,http://127.0.0.1:5173,http://localhost:5173"


def port_in_use(port: int) -> bool:
    import socket

    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def wait_for(url: str, proc: subprocess.Popen, seconds: float = 30) -> None:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if proc.poll() is not None:
            raise SystemExit(f"service exited early: {proc.args!r}")
        try:
            httpx.get(url, timeout=1)
            return
        except httpx.HTTPError:
            time.sleep(0.2)
    raise SystemExit(f"{url} did not come up")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--auth", action="store_true", help="require API keys (AUTH_ENABLED=true)")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--sample-port", type=int, default=9000)
    args = parser.parse_args(argv)

    sample_url = f"http://127.0.0.1:{args.sample_port}"
    env = {
        **os.environ,
        # Origins allowed to call the API from a browser: the console on GitHub Pages and the
        # Vite dev server. Override with CORS_ORIGINS.
        "CORS_ORIGINS": os.environ.get("CORS_ORIGINS", DEFAULT_CORS),
        "AUTH_ENABLED": "true" if args.auth else "false",
        "JOBS_ENABLED": "true",
        "SAMPLE_APP_URL": sample_url,
    }
    busy = [p for p in (args.api_port, args.sample_port) if port_in_use(p)]
    if busy:
        print(
            f"error: port {' and '.join(map(str, busy))} already in use. Is another stack still "
            "running (stop it with Ctrl-C in its terminal)? Or pass --api-port/--sample-port.",
            file=sys.stderr,
        )
        return 2
    procs: List[subprocess.Popen] = []
    try:
        for module, port in (("sample_app.main", args.sample_port), ("app.main", args.api_port)):
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    f"{module}:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--log-level",
                    "warning",
                ],
                cwd=str(REPO),
                env=env,
            )
            procs.append(proc)
            wait_for(f"http://127.0.0.1:{port}/", proc)
        api = f"http://127.0.0.1:{args.api_port}"
        print(f"Framework API  {api}   (docs {api}/docs, dashboard {api}/dashboard)")
        print(f"Test console   {api}/console   (or npm run dev in frontend/ -> :5173)")
        print(f"Sample app     {sample_url}/health")
        print(
            "Hosted console https://githavoc.github.io/BITS/ "
            f"(allowed origins: {env['CORS_ORIGINS']})"
        )
        print(
            f"Auth {'ON: create keys with scripts/manage_keys.py' if args.auth else 'off'}; "
            "jobs on. Ctrl-C to stop."
        )
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
        return 1
    except KeyboardInterrupt:
        return 0
    finally:
        for proc in procs:
            if proc.poll() is None:
                proc.terminate()
        for proc in procs:
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())

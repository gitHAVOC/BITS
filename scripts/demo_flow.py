"""Jenkins-less demo: register LOW/MEDIUM/HIGH sample changes, validate one, deploy, roll back.

Requires the framework API and the sample app to be running (see README). Prints each step.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import REPO_ROOT, ApiClient, ScriptError, framework_url  # noqa: E402

SAMPLES = [
    ("Update application header", "Minor UI modification", (20, 20, 20, 20)),
    ("Modify payment validation", "Update payment processing validation", (60, 50, 50, 40)),
    ("Modify booking service", "Major change to critical booking functionality", (95, 90, 95, 90)),
]


def step(*args: str) -> int:
    print(f"\n$ python {' '.join(args)}", flush=True)
    return subprocess.call([sys.executable, *args], cwd=str(REPO_ROOT))


def main() -> int:
    api = ApiClient(framework_url())
    sample_url = os.environ.get("SAMPLE_APP_URL", "http://127.0.0.1:9000")
    try:
        ids = []
        for title, description, (imp, cpx, crit, hist) in SAMPLES:
            created = api.post(
                "/api/changes",
                {
                    "title": title,
                    "description": description,
                    "impact": imp,
                    "complexity": cpx,
                    "criticality": crit,
                    "history": hist,
                },
            )
            ids.append(created["change_id"])
            print(
                f"change {created['change_id']}: {title}: "
                f"{created['risk_score']} {created['risk_level']}"
            )
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    rc = step("scripts/validate.py", "--change-id", str(ids[1]))
    rc = rc or step("scripts/deploy.py", "deploy", "--version", "v2", "--url", sample_url)
    rc = rc or step("scripts/deploy.py", "rollback", "--url", sample_url)
    print("\nSummary:", api.get("/api/reports/summary"))
    return rc


if __name__ == "__main__":
    sys.exit(main())

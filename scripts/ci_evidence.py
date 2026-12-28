"""Register the checked-out commit and archive per-build evidence without API keys."""

import argparse
import json
import os
import subprocess
from pathlib import Path

from scripts._common import ApiClient, framework_url


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["register", "export", "baseline"])
    parser.add_argument("--id", type=int)
    args = parser.parse_args()
    if args.action == "baseline":
        from scripts.adapters.artifact import ArtifactDirectoryAdapter
        from scripts.adapters.base import HttpVerifier

        if not os.getenv("ARTIFACT_ROOT"):
            raise RuntimeError("Set ARTIFACT_ROOT to the shared local staging directory")
        target = ArtifactDirectoryAdapter(HttpVerifier("http://127.0.0.1:9000"))
        if not (target.current / "VERSION").exists():
            if not target.release("baseline").exists():
                target.package("baseline", Path("sample_app/store"))
            target.deploy("baseline")
        return
    api = ApiClient(framework_url())
    if args.action == "register":
        commit = subprocess.check_output(
            ["git", "log", "-1", "--format=%H %s"], text=True, encoding="utf8"
        ).strip()
        data = json.loads(Path("change.json").read_text(encoding="utf8"))
        data["description"] = commit + "\n" + data["description"]
        print(api.post("/api/changes", data)["change_id"])
    else:
        base = f"/api/changes/{args.id}"
        evidence = {
            path or "change": api.get(base + ("/" + path if path else ""))
            for path in [
                "",
                "breakdown",
                "policy",
                "validation-runs",
                "gate",
                "pipeline-runs",
                "audit",
            ]
        }
        Path("evidence").mkdir(exist_ok=True)
        Path("evidence/change.json").write_text(json.dumps(evidence, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()

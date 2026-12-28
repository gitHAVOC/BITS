"""Produce a portable, non-sensitive summary from a completed benchmark."""

import csv
import json
import statistics
import sys
from pathlib import Path
from typing import List, Optional


def average(rows: List[dict], key: str) -> Optional[float]:
    values = [r[key] for r in rows if r[key] is not None]
    return round(statistics.mean(values), 2) if values else None


def summarize(folder: Path) -> dict:
    data = json.loads((folder / "evaluation.json").read_text(encoding="utf-8"))
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    with (folder / "summary.csv").open(encoding="utf-8") as stream:
        totals = {r["experiment"]: r for r in csv.DictReader(stream) if r["tier"] == "ALL"}
    results = []
    for key, overall in totals.items():
        rows = [r for r in data if r["experiment"] == key]
        assert len(rows) == int(overall["runs"])
        failed = [r["failure_blocked"] for r in rows if r["failure_blocked"] is not None]
        results.append(
            {
                "strategy": key,
                "coverage": average(rows, "coverage_pct"),
                "unnecessary": average(rows, "unnecessary_pct"),
                "blocked": sum(failed),
                "failed": len(failed),
                "detection": average(rows, "detection_ms"),
                "overhead": average(rows, "registration_validation_overhead_ms"),
                "detected": int(overall["defects_detected"]),
                "injected": int(overall["defects_injected"]),
                "rollbacks": int(overall["rollback_successes"]),
                "unhealthy": int(overall["unhealthy_after_pipeline"]),
                "checks": float(overall["avg_checks_executed"]),
            }
        )
    shifts = {r["scenario"] for r in data if r["tier"] != r["equal_weight_tier"]}
    return {
        "seed": manifest["seed"],
        "scenarios": len({r["scenario"] for r in data}),
        "reclassified": len(shifts),
        "results": results,
    }


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    print(json.dumps(summarize(folder), indent=2))

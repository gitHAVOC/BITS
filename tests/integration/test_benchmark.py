"""Experiment harness: workload determinism, recording through the API, outputs."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path
from typing import List

import pytest
from fastapi.testclient import TestClient

from app.risk import calculate_risk, required_checks
from scripts import benchmark as bm
from scripts._common import ApiClient


class FakeTarget:
    """In-memory deployment target: a version with a fault marker is unhealthy."""

    def __init__(self) -> None:
        self.version = self.previous = "v1"

    def reset(self) -> None:
        self.version = self.previous = "v1"

    @staticmethod
    def _ok(version: str) -> bool:
        return "-fault-" not in version

    def deploy(self, version: str, verify: bool) -> bm.DeployOutcome:
        self.previous, self.version = self.version, version
        if not verify or self._ok(version):
            return bm.DeployOutcome(0, 1)
        self.version = self.previous
        return bm.DeployOutcome(1, 1)

    def current_version(self) -> str:
        return self.version

    def healthy(self) -> bool:
        return self._ok(self.version)


def always_pass(command: List[str]) -> tuple:
    return True, "ok"


def run(client: TestClient, label: str, runs: int = 4, seed: int = 7) -> List[dict]:
    cfg = bm.HarnessConfig(runs=runs, seed=seed, defect_rate=0.5, fault_rate=0.5, run_label=label)
    api = ApiClient("http://testserver", client)
    workload = bm.run_experiments(cfg, api, FakeTarget(), always_pass, "py", log=lambda _: None)
    return bm.fetch_rows(api, label, workload)


# --- Workload ---------------------------------------------------------------------


def test_workload_is_deterministic_and_balanced() -> None:
    a = bm.generate_workload(30, 42, 0.2, 0.2)
    b = bm.generate_workload(30, 42, 0.2, 0.2)
    assert a == b
    assert a != bm.generate_workload(30, 43, 0.2, 0.2)
    assert Counter(s.tier for s in a) == {"LOW": 30, "MEDIUM": 30, "HIGH": 30}
    for tier in ("LOW", "MEDIUM", "HIGH"):
        specs = [s for s in a if s.tier == tier]
        assert sum(1 for s in specs if s.defect) == 6
        assert sum(1 for s in specs if s.fault) == 6
    assert all(calculate_risk(*s.factors)[1] == s.tier for s in a)
    assert [s.index for s in a] == list(range(90))


def test_factor_stream_independent_of_rates() -> None:
    low = bm.generate_workload(10, 1, 0.0, 0.0)
    high = bm.generate_workload(10, 1, 1.0, 1.0)
    assert sorted(s.factors for s in low) == sorted(s.factors for s in high)


def test_fault_versions() -> None:
    spec = bm.ChangeSpec(3, "LOW", (1, 1, 1, 1), None, "crash")
    assert spec.version == "v5-fault-crash"
    assert bm.ChangeSpec(3, "LOW", (1, 1, 1, 1), None, None).version == "v5"


def test_rates_validated() -> None:
    with pytest.raises(ValueError):
        bm.generate_workload(5, 1, 1.5, 0.0)


# --- End to end with fakes ---------------------------------------------------------


def test_everything_is_recorded_through_the_api(client: TestClient) -> None:
    rows = run(client, "lbl-api")
    assert len(rows) == 4 * 3 * 3
    assert len(client.get("/api/experiment-runs", params={"run_label": "lbl-api"}).json()) == 36
    hi = next(
        r
        for r in rows
        if r["experiment"] == "B"
        and r["risk_level"] == "HIGH"
        and r["validation_outcome"] == "PASSED"
    )
    approvals = client.get(f"/api/changes/{hi['change_id']}/approvals").json()
    assert approvals[0]["approver"] == bm.APPROVER
    modes = {
        v["mode"] for v in client.get(f"/api/changes/{rows[0]['change_id']}/validation-runs").json()
    }
    assert modes == {"conventional"}  # rows are sorted, experiment A first


def test_paired_design_and_ground_truth(client: TestClient) -> None:
    rows = run(client, "lbl-truth")
    by_exp = {e: {r["spec_index"]: r for r in rows if r["experiment"] == e} for e in "ABC"}
    assert by_exp["A"].keys() == by_exp["B"].keys() == by_exp["C"].keys()
    for idx, a in by_exp["A"].items():
        b, c = by_exp["B"][idx], by_exp["C"][idx]
        assert (a["injected_defect"], a["injected_fault"]) == (
            b["injected_defect"],
            b["injected_fault"],
        )
        assert a["checks_planned"] == 6
        if a["injected_defect"]:
            assert a["defect_detected"]  # conventional runs every check
            in_policy = a["injected_defect"] in required_checks(a["risk_level"])
            assert b["defect_detected"] == in_policy == c["defect_detected"]
    # Experiment C never leaves the target unhealthy; A and B do for faulty deploys.
    assert all(r["service_healthy_after"] for r in by_exp["C"].values())
    for exp in "AB":
        for r in by_exp[exp].values():
            faulty_deploy = r["deploy_attempted"] and r["injected_fault"]
            assert r["service_healthy_after"] == (not faulty_deploy)
            assert not r["verification_failed"] and not r["rollback_attempted"]
    for r in by_exp["C"].values():
        if r["deploy_attempted"] and r["injected_fault"]:
            assert r["verification_failed"] and r["rollback_succeeded"]
            assert not r["deploy_succeeded"]


def test_outputs_schema_and_determinism(client: TestClient, tmp_path: Path) -> None:
    first = bm.write_outputs(tmp_path / "one", run(client, "det-1"), charts=False)
    second = bm.write_outputs(tmp_path / "two", run(client, "det-2"), charts=False)
    one = (tmp_path / "one" / "summary.csv").read_bytes()
    assert one == (tmp_path / "two" / "summary.csv").read_bytes()
    assert first["defects"] == [
        {**d, "change_id": first["defects"][i]["change_id"]}
        for i, d in enumerate(second["defects"])
    ]
    for name, columns in [
        ("raw_runs.csv", bm.RAW_COLUMNS),
        ("summary.csv", bm.SUMMARY_COLUMNS),
        ("timing.csv", bm.TIMING_COLUMNS),
        ("comparison.csv", bm.COMPARISON_COLUMNS),
        ("defects.csv", bm.DEFECT_COLUMNS),
    ]:
        with open(tmp_path / "one" / name, encoding="utf-8") as handle:
            assert next(csv.reader(handle)) == columns
    with open(tmp_path / "one" / "summary.csv", encoding="utf-8") as handle:
        summary = list(csv.DictReader(handle))
    assert {(r["experiment"], r["tier"]) for r in summary} == {
        (e, t) for e in "ABC" for t in ("LOW", "MEDIUM", "HIGH", "ALL")
    }


def test_summary_formulas_against_hand_counts(client: TestClient) -> None:
    rows = run(client, "lbl-formula")
    summary = {(s["experiment"], s["tier"]): s for s in bm.summary_rows(rows)}
    for exp in "ABC":
        g = [r for r in rows if r["experiment"] == exp]
        s = summary[(exp, "ALL")]
        attempts = sum(r["deploy_attempted"] for r in g)
        ok = sum(r["deploy_succeeded"] for r in g)
        assert s["deploy_attempts"] == attempts
        assert s["deployment_success_rate_pct"] == pytest.approx(100 * ok / attempts)
        assert s["checks_executed_total"] == sum(r["checks_executed"] for r in g)
        assert s["avg_checks_executed"] == pytest.approx(s["checks_executed_total"] / len(g))


def test_comparison_uses_reduction_formula() -> None:
    rows = []
    for exp, ms in (("A", (4000, 6000)), ("B", (1000, 3000))):
        for i, v in enumerate(ms):
            rows.append(
                {"experiment": exp, "spec_index": i, "risk_level": "LOW", "validation_ms": v}
            )
    low = next(r for r in bm.comparison_rows(rows) if r["tier"] == "LOW")
    assert low["baseline_mean_s"] == 5.0 and low["proposed_mean_s"] == 2.0
    assert low["validation_time_reduction_pct"] == pytest.approx(60.0)  # (5-2)/5*100
    assert low["n_pairs"] == 2


def test_cli_quick_defaults() -> None:
    args = bm.parse_args(["--quick"])
    assert (args.runs, args.defect_rate, args.fault_rate) == (2, 0.5, 0.5)
    assert bm.parse_args([]).runs == 30
    with pytest.raises(SystemExit):
        bm.parse_args(["--experiments", "A,D"])

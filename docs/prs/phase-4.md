# PR: phase-4-benchmark

## What changed
- `scripts/benchmark.py`: seeded workload (`--runs` per tier, `--seed`, `--defect-rate`, `--fault-rate`), Experiments A/B/C on the same paired change set, interleaved per change, HIGH approvals by `benchmark-bot`, the real gate before every deploy, independent health oracle after every run. The harness starts its own framework API (own database) and sample app on ephemeral ports and talks to them only over HTTP; all data is recorded through the API and read back from `/api/experiment-runs`.
- Outputs in `results/<timestamp>/`: `raw_runs.csv`, `summary.csv` (deterministic outcome metrics), `timing.csv` (mean, SD, 95% CI), `comparison.csv` (reduction %, paired t-test, Wilcoxon signed-rank for B vs A and C vs A, per tier and overall), `defects.csv` (every injected defect, detected or missed, and whether its check was planned), four PNG charts, `report.md`, `manifest.json` (seed, command, commit).
- `scripts/stats.py`: t distribution, CI, paired t-test, Wilcoxon, Part E formulas, stdlib only.
- `scripts/charts.py` (matplotlib, dev-only, justified: the dissertation needs figures; the framework never imports it).
- `make benchmark`, `make benchmark-quick`; `docs/EVALUATION.md` (design, metrics, statistical method and justification, threats to validity).

## Discrepancies resolved
- `summary.csv` reproducibility vs wall-clock metrics: timing moved to `timing.csv` (D-021).
- Deployment success needs a ground truth independent of the pipeline (D-022).

## How it was tested
- `pytest`: **226 passed** (Phase 3: 199). Harness tests use an in-memory target and runner against the real API (TestClient): determinism of `summary.csv` under a fixed seed, CSV schemas, paired design and ground truth (A detects every defect; B/C detect exactly those whose check is in the tier policy; C never ends unhealthy; A/B end unhealthy exactly for faulty deploys), formulas against hand counts, reduction formula. Stats tests against closed forms (df 1, 2), textbook t quantiles and hand-computed t and Wilcoxon values.
- A real `--quick` run (18 runs, 174 s) completed end to end with charts; reviewed the charts visually and fixed axis, legend and CI rendering.
- The full run (`--runs 30 --seed 42`) executes from a pinned worktree (D-026); its results are added in Phase 8.

Tests: before 199, after 226.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

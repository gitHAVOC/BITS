# PR: phase-3-instrumentation

## What changed
- Migration 5: `validations.duration_ms`, `validations.mode`, `validations.run_id`, `pipeline_runs.duration_ms`, new `experiment_runs` table (fields from the prompt plus `injected_defect`, `defect_detected`, `injected_fault`, `service_healthy_after`, `deploy_ms`; D-018), indexed by `change_id`, `experiment`, `run_label`.
- `scripts/validate.py`: per-check wall-clock timing posted as `duration_ms`; `--mode risk-based|conventional` recorded on every row with a shared `run_id`; returns a `ValidationReport` (planned, executed, total ms, failed check); test-only `INJECT_FAILURE` / `--inject-failure` (D-016).
- `sample_app/main.py`: fault injection via `FAULT_MODE` or a `-fault-<mode>` version (`bad-health`, `bad-version`, `slow`, `crash`), documented in the module docstring; default unchanged. It also honours `ARTIFACT_ROOT` (used by Phase 7).
- `scripts/deploy.py --skip-verify` for the Experiment A/B baselines (D-020); `fwctl.py record-pipeline --duration-ms`; Jenkins posts `currentBuild.duration`.
- API: `POST/GET /api/experiment-runs`, `GET /api/reports/experiments?run_label=` (per experiment, overall and per tier); `/api/reports/summary` gains `validation_runs_by_tier`, `avg_validation_ms_by_tier`, `avg_checks_executed_by_tier` (additive).
- Dedicated `tests/integration/` and `tests/smoke/` modules (created in Phase 1) are the check targets; smoke tests start real services on ephemeral ports.

## How it was tested
- `pytest`: **199 passed** (Phase 2: 173). New: conventional vs risk-based planning, mode/run_id/duration recording, policy restriction outside conventional mode, deterministic injection with evidence marker, injection outside the plan is missed, sample-app fault modes in-process, experiment-run validation and report arithmetic, summary averages, skip-verify.
- Smoke: for **each** fault mode a real sample-app process gets `v2-fault-<mode>` deployed; `deploy.py` exits 1, the rollback is verified (`v1`, `UP`), and the pipeline run with `rollback_status=SUCCESS` and `duration_ms` is recorded through `fwctl.py`.

Tests: before 173, after 199.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

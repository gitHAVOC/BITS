# PR: phase-1-hardening

## What changed
- **1.1 Exact tiers.** `app/risk.py` classifies from the integer total `impact*35 + complexity*25 + criticality*25 + history*15` (`classify_total`), with `WEIGHTS`, `WEIGHT_PERCENT`, `THRESHOLDS`, `POLICY` constants. `calculate_risk(92,56,79,27)` is now `(70.0, "HIGH")`, `(51,15,55,31)` is `(40.0, "MEDIUM")`.
- **1.2 Doc values.** Sample MEDIUM is 52.0 and HIGH is 93.0, asserted in tests and corrected in README.
- **1.3 Test honesty and isolation.** `tests/conftest.py` gives every test its own SQLite file and version files (env resolved at call time); `TestClient` used as a context manager so the lifespan runs. Tests split into `tests/unit`, `tests/integration`, `tests/smoke`, markers assigned by directory. New coverage: reassess (with/without body, 404, 422), 400 status, 422 payloads, DB-level FK enforcement, pipeline and validation history ordering, CSV content, summary aggregation, audit ordering.
- **1.3b Typed vocabularies.** `check_name` and the five pipeline statuses are `Literal` types (422 on unknown). A check outside the change's policy is rejected (422).
- **1.4 `validate.py`.** One-line failure reason, failure recorded, remaining checks SKIPPED ("skipped after earlier failure"), exit 1; `manual_approval` recorded SKIPPED ("handled by pipeline approval gate"); checks selected by marker (`-m unit|integration|smoke`), smoke is a real end-to-end module; `pip check` runs in the project venv and its output is printed; `--dry-run`, `--api-url`.
- **1.5 `deploy.py`.** Exit codes 0/1/2, `verify` action, retries with exponential backoff (`--retries/--backoff/--timeout`, env equivalents), bounded `data/version_history.txt`, atomic version-file writes, no tracebacks. Runs on Python 3.9.
- **1.6 Jenkinsfile.** Real "Environment Checks" stage (python version, ruff, compileall; no tests), workspace venv, `scripts/fwctl.py` builds all JSON (no hand-escaped curl), `isUnix()`/`bat` support, parameter validation, a single `post { always }` that records the run once with correct statuses.
- **1.7 Audit immutability.** SQLite triggers abort UPDATE and DELETE on `audit`. Audit keeps no FK, so cascades cannot remove it.
- **1.8 Migrations.** `schema_version` table, ordered idempotent migrations, `add_column` guarded by `PRAGMA table_info`; a v1.1 database upgrades in place (tested).
- **1.9 Tooling.** `pyproject.toml` (ruff), `requirements-dev.txt`, `Makefile` (`install`, `test`, `lint`, `format`, `run-api`, `run-sample`, `run-flow`), `.env.example`, `.gitignore` additions, `scripts/demo_flow.py`.

## Backward compatibility (flagged)
- Factors are strict integers: `"50"` and `true` were accepted by v1.1 and now get 422 (D-009).
- `check_name` outside the six known names or outside the change's policy now gets 422 (was accepted).
- Unknown pipeline status strings now get 422 (were accepted).
- `GET /` reports `version: 1.2.0`. All paths and response shapes are otherwise unchanged; `status` keeps its v1.1 400 contract (D-004).

## How it was tested
- Regression tests were written first. Against the v1.1 float algorithm the new risk tests failed (12 failed, including `factors5-70.0-HIGH`, `factors4-40.0-MEDIUM` and the 300k property test); with the trigger migration removed, the audit tests failed (3 failed). Both pass after the fix.
- `pytest`: **138 passed**. `ruff check .` and `ruff format --check .`: clean.
- Live run against both services: `scripts/demo_flow.py` (LOW 20.0, MEDIUM 52.0, HIGH 93.0, validate MEDIUM, deploy v2, rollback) and `validate.py` on the HIGH change running all five real checks + approval SKIPPED.
- Jenkinsfile: **not executed** (no Jenkins or Docker on this machine). Reviewed manually: Groovy syntax, every `sh`/`bat` path, status values against the API's `Literal` vocabularies, `post { always }` single recording.

## Deferred
Policy enforcement (Phase 2), instrumentation (Phase 3), mypy (Phase 9).

Tests: before 12, after 138.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

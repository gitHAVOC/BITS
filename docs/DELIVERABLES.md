# Deliverables map

Each item of the *Final Project Deliverables Checklist* in the implementation document (v1.1),
mapped to the files and tests that satisfy it.

| # | Checklist item | Where | Evidence (tests / checks) | Status |
|---|---|---|---|---|
| 1 | Complete Python source code (`app/`, `sample_app/`, `scripts/`, `tests/`) | `app/`, `sample_app/`, `scripts/`, `scripts/adapters/`, `tests/` | full suite: `pytest` (count in README); `ruff check`, `ruff format --check`, `mypy app scripts` | Done |
| 2 | SQLite relational database with automated schema initialisation and audit logging | `app/db.py` (ordered idempotent migrations, `schema_version`, FK on every connection, append-only audit triggers), `docs/DATABASE.md` (generated) | `tests/integration/test_db.py` (FK enforcement, audit UPDATE/DELETE rejected, cascade keeps audit, v1.1 database upgrades in place, idempotent migrations); `tests/unit/test_gen_docs.py` (schema doc cannot drift) | Done |
| 3 | RESTful FastAPI backend with interactive OpenAPI (`/docs`) | `app/main.py`, `docs/API.md` (generated from `app.openapi()`) | `tests/integration/test_api_*.py`, `test_gate.py`, `test_reports.py`, `test_auth.py`, `test_dashboard_api.py`; `tests/unit/test_gen_docs.py` | Done |
| 4 | Weighted risk assessment engine and policy mapping module | `app/risk.py` (`WEIGHTS`, `THRESHOLDS`, integer-exact `classify_total`, `POLICY`) | `tests/unit/test_risk.py` (boundaries 40.00/70.00, 300k-vector property test, documented samples 20.0/52.0/93.0), `tests/unit/test_policy.py` | Done |
| 5 | Risk-based validation runner and automated deployment/rollback scripts | `scripts/validate.py`, `scripts/deploy.py`, `scripts/adapters/`, `scripts/fwctl.py` | `tests/integration/test_validate_script.py`, `tests/unit/test_deploy_script.py`, `tests/integration/test_deploy_gate.py`, `tests/unit/test_adapters.py`; smoke: every fault mode rolls back (`tests/smoke/test_end_to_end.py`) | Done |
| 6 | Automated unit and API integration test suite (pytest) | `tests/unit/`, `tests/integration/`, `tests/smoke/` (markers by directory) | `pytest`; coverage gate in CI | Done |
| 7 | Declarative Jenkins CI/CD pipeline (`Jenkinsfile`) | `Jenkinsfile` (Environment Checks, policy, validation, approval with identity, Gate Check, deploy with adapter, verification, single `post { always }` record) | Every script it calls is tested; **the Jenkinsfile itself was reviewed manually, not executed** (no Jenkins available) | Done, not executed |
| 8 | Architecture, database schema and experimental evaluation report | `docs/ARCHITECTURE.md` (component, 4 sequence, deployment diagrams), `docs/DATABASE.md`, `docs/EVALUATION.md` (+ `results/`), `docs/DECISIONS.md`, `docs/LIMITATIONS.md` | Evaluation numbers come from the committed run in `results/` with seed and command | Done |

## Part F enhancements (next-phase scope)

| Part F item | Where | Status |
|---|---|---|
| Dedicated integration and end-to-end smoke modules instead of keyword filtering | `tests/integration/`, `tests/smoke/`, `pytest.ini` markers, `validate.py` selects with `-m` | Done |
| Lightweight web dashboard | `/dashboard` (`app/static/dashboard/`) | Done |
| Authenticated approver identity, justification, timestamps | `approvals` table (`approver` from key, `key_id`, `on_behalf_of`, `justification`, `created_at`) | Done |
| API key or JWT authentication and RBAC | `app/auth.py`, `scripts/manage_keys.py` (D-027) | Done |
| Deployment adapters beyond the version file (artifacts, IIS staging) | `scripts/adapters/` | Done; real IIS not run (D-037) |
| Multi-run benchmark experiments A, B, C | `scripts/benchmark.py`, `results/`, `docs/EVALUATION.md` | Done |

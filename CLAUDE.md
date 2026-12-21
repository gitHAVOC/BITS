# BITS: Risk-Based Automated Framework for Software Change Validation and Deployment Verification

BITS Pilani M.Tech (Software Systems) dissertation project. This file is standing context. Read it at the start of every session. The phased work plan lives in `CLAUDE_CODE_PROMPT.md`.

## What this project is

A FastAPI + SQLite framework that registers software changes, scores their risk with a weighted formula, maps the risk tier to a validation policy, runs only the checks that tier requires, gates deployment (manual approval for HIGH), verifies the deployed version over HTTP, and rolls back automatically on failure. Jenkins orchestrates the pipeline. The research claim: risk-based validation cuts validation time without losing defect detection, and post-deployment verification plus auto-rollback improves release stability. Three experiments (A, B, C) must be able to demonstrate this with real measured data.

## Stack

Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLite 3 (stdlib `sqlite3`, foreign keys ON), pytest + FastAPI TestClient, requests/httpx, Jenkins declarative pipeline.

## Layout

```
app/main.py            Framework backend: API, risk engine, policy, persistence, reports
sample_app/main.py     Deployment target (port 9000), exposes / and /health with version
scripts/validate.py    Risk-based validation runner, posts evidence to the API
scripts/deploy.py      Deploy, verify /health version, rollback
tests/test_framework.py  Unit (risk/policy) and API integration tests
data/                  Runtime DB and version files (git-ignored)
Jenkinsfile            CI/CD pipeline with approval gate and auto-rollback
docs/                  Source implementation document (.docx) and generated docs
```

## Commands

```bash
python -m venv venv && source venv/bin/activate     # Windows: venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload    # framework API, /docs for Swagger
uvicorn sample_app.main:app --host 127.0.0.1 --port 9000      # target app
pytest -v                                                      # full suite
python scripts/validate.py --change-id 1
python scripts/deploy.py deploy --version v2 --url http://127.0.0.1:9000
python scripts/deploy.py rollback --url http://127.0.0.1:9000
```

Both services must run from the repo root so they share `data/`.

## Domain rules (do not change without being asked)

Risk score = impact*0.35 + complexity*0.25 + criticality*0.25 + history*0.15. Each factor is an integer 0 to 100. Tiers: score >= 70 HIGH, >= 40 MEDIUM, otherwise LOW.

Policy by tier:
- LOW: unit_tests, configuration_validation
- MEDIUM: LOW checks + dependency_validation, integration_tests
- HIGH: MEDIUM checks + expanded_smoke_tests, manual_approval (approval gate required)

Validation statuses: PASSED, FAILED, SKIPPED. Audit events are append-only.

## Invariants

1. Tier boundaries must be exact. Use integer arithmetic for classification (see Phase 1 in the prompt). Never classify from a float that has been through `*0.35`.
2. The audit table is append-only. No code path may UPDATE or DELETE audit rows.
3. Every state change writes an audit event in the same transaction as the change.
4. Foreign keys stay enforced (`PRAGMA foreign_keys = ON` on every connection).
5. Tests must never touch `data/framework.db`. Each test gets its own temporary database.
6. Existing endpoint paths and response shapes stay backward compatible unless a change is explicitly flagged in the PR description.
7. No secrets in the repo. Config comes from environment variables (`DB_PATH`, `VERSION_FILE`, `BACKUP_FILE`, `FRAMEWORK_URL`, and new ones documented in README).

## Conventions

- Type hints everywhere. `ruff` for lint and format, `mypy` on `app/` and `scripts/` once Phase 9 lands.
- Pydantic models use `Literal` or `Enum` for any fixed vocabulary (statuses, check names, roles).
- Scripts exit non-zero on failure with a one-line reason; no raw tracebacks for expected failures.
- New dependencies need a one-line justification in the PR. Prefer the standard library.
- Every bug fix gets a regression test that fails before the fix and passes after.
- Keep functions small. Database access stays behind helper functions, not inline in route handlers, once the file grows past one screen per concern (split `app/main.py` into modules in Phase 1 only if it can be done without changing behavior).

## Git workflow

- One branch per phase: `phase-N-short-name`. Never commit to `main` directly.
- Small, atomic commits with imperative messages (`Fix tier classification at float boundaries`).
- Open a PR per phase with: what changed, why, how it was tested, anything deferred.
- Do not rewrite shared history or force-push.

## Definition of done (every phase)

`pytest` green, `ruff` clean, new behavior covered by tests, README/docs updated, no unrelated changes, PR description written.

## Known issues in the source document (v1.1)

These were found by reviewing the document. Phase 0 and 1 of the prompt resolve them. Do not "fix" them by editing tests to match wrong numbers.

- Doc says expected scores for the sample MEDIUM and HIGH changes are 51.5 and 92.0. The formula gives 52.0 and 93.0.
- Doc says `pytest -v` yields 13 passed. The test file contains 12 tests.
- Float arithmetic misclassifies exact boundary scores (example: 92,56,79,27 gives 69.99999999999999 and lands in MEDIUM instead of HIGH).
- `expanded_smoke_tests` runs the entire suite, so it is a superset of the other checks, not a distinct check.
- The summary claims a Stage 2 lint/pre-check was added to the Jenkinsfile; the Jenkinsfile has no such stage.
- The policy is advisory only: nothing stops a deploy when required checks failed or approval is missing.
- The audit trail is described as immutable but nothing enforces it.
- Document text extraction can show box-drawing characters (`│`) where code needs `|` (`str | None`, `|| true`). Verify these against the real source.

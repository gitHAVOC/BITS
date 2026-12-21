# PR: phase-9-ci

## What changed
- `.github/workflows/ci.yml`: matrix on Python 3.9, 3.11, 3.12 (D-039) with pip cache; `ruff check`, `ruff format --check`, `mypy app scripts`, `gen_docs.py --check`, `pytest` with coverage (`--cov-fail-under=85`, D-038); then a separate `benchmark --quick` job that uploads its CSV/PNG/report as an artifact.
- mypy configured in `pyproject.toml` (strict-ish: `disallow_untyped_defs`, `check_untyped_defs`); the codebase passes with no ignores added. Two real type errors were fixed (chart error-bar type, route path access).
- `Makefile`: `lint` now includes mypy and the docs check; new `coverage` and `docs` targets.
- `Dockerfile`, `docker-compose.yml`, `.dockerignore`: framework, sample app and a Jenkins-less demo. **Not built here** (no Docker; D-040).
- `CONTRIBUTING.md`: the phase/branch workflow and the rules that are easy to break.
- Dev dependencies (justified): `mypy`, `types-requests` (type checking), `pytest-cov` (coverage gate).

## Jenkinsfile
Kept as the primary CI/CD artifact (dissertation deliverable); the GitHub workflow is additional.

## How it was tested
- `make lint` (ruff, format, mypy: "no issues found in 29 source files", docs check) passes.
- `pytest --cov`: **303 passed, 1 skipped**, total coverage 89%.
- Workflow and compose files parse as YAML; the workflow itself has not run (no remote repository).

Tests: before 301 (+1 skipped), after 303 (+1 skipped).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

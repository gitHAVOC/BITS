# Changelog

## 1.0.0 (2026-12-22)

First release of the Risk-Based Automated Framework for Software Change Validation and
Deployment Verification (BITS Pilani M.Tech dissertation). It implements the v1.1
specification and its Part F next-phase scope. (The specification document's "v1.1" is a
document revision; this is the first versioned release of the software.)

### Framework (backend)
- FastAPI + SQLite API: change registration, integer-exact risk scoring (tiers at 40.00 and
  70.00), tier-to-policy mapping, validation results, pipeline runs, audit trail.
- Enforced deployment gate: every required check's latest result must be PASSED, and HIGH
  changes need an APPROVED decision; raising a change's tier invalidates the results the new
  tier adds; audited overrides.
- Append-only audit trail (SQLite triggers), ordered schema migrations, foreign keys on.
- API-key authentication with submitter / approver / admin roles, approver identity from the
  key, audit actor, write rate limiting, input limits, CSV formula-injection protection.
- Jobs API that runs the real validation and deployment scripts as the caller.
- Static read-only dashboard at `/dashboard`; generated API and database documentation.

### Scripts
- `validate.py`: risk-based or conventional validation with per-check timing and test-only
  defect injection; `deploy.py`: gate check, deployment through local / artifact / IIS
  adapters, HTTP verification with retries, automatic rollback, bounded version history.
- `benchmark.py`: Experiments A, B, C with paired statistics and charts; `manage_keys.py`,
  `fwctl.py`, `dev_stack.py`, `serve.py`.

### Test console (frontend)
- React + TypeScript console: register changes with a live risk preview, run validation and
  deployments, inject faults, approve, gate, roll back, audit trail, and six end-to-end
  scenarios. Hosted at https://githavoc.github.io/ against the public demo API on Render.

### Evaluation
- N=30 per tier, seed 42 (`results/full-n30-s42/`): validation time reduced by 50.3% overall
  (LOW 90.5%, MEDIUM 61.2%, HIGH not significant); risk-based selection detected 12 of 18
  injected defects (all misses in checks the tier does not run); verification and automatic
  rollback left 0 of 14 faulty deployments unhealthy, against 14 without it. Same-seed reruns
  reproduce `summary.csv` exactly.

### Quality
- 328 backend tests (unit, integration, live smoke) and 13 frontend tests; ruff, mypy,
  generated-docs drift check; GitHub Actions CI; Jenkinsfile pipeline.

# Design decisions and resolved discrepancies

Running log. Newest entries at the bottom. Each entry: context, decision, consequence.

## D-001 Python 3.9 compatibility (2026-12-21)
The spec requires Python 3.11+, but the development machine only has Python 3.9.6 and no installer tooling. The project owner chose to proceed on 3.9.
Decision: all code must run on Python 3.9 through 3.12. Modules use `from __future__ import annotations`; Pydantic models and FastAPI signatures use `Optional[...]`/`Union[...]` (Pydantic evaluates annotations at runtime and PEP 604 unions fail there on 3.9). `ruff` targets `py39`.
Consequence: the code also runs unchanged on 3.11/3.12 (CI matrix). Moving to 3.11+ later only requires lifting the target version.

## D-002 No remote, no `gh` (2026-12-21)
The folder was not a git repository and the `gh` CLI is not installed, so pull requests cannot be opened.
Decision: one local branch per phase, stacked (`phase-N` branches from `phase-(N-1)`), and the PR description is written to `docs/prs/phase-N.md`. `main` holds only an empty root commit and is never committed to.
Consequence: to publish, push the branches and open PRs in order, or fast-forward `main` to the last phase branch.

## D-003 Split `app/main.py` into modules (Phase 1)
`app/config.py` (env at call time), `app/db.py` (connections, migrations, triggers), `app/risk.py` (formula, tiers, policy), `app/models.py` (typed requests), `app/repository.py` (SQL helpers), `app/main.py` (routes). `from app.main import app, calculate_risk, get_policy, initialize_db` still works. The module-level `app.main.DB_PATH` constant was removed: the path is resolved per connection from `DB_PATH`, which is what lets every test use its own database.

## D-004 Validation status keeps HTTP 400 (Phase 1)
The prompt asks both for "invalid validation status (400)" and for unknown vocabulary values to get 422. v1.1 accepted a case-insensitive status and answered an invalid one with 400. To stay backward compatible, `status` keeps that contract (400, case-insensitive) and advertises its enum in OpenAPI. All *new* typed fields (`check_name`, the five pipeline statuses) are `Literal` types and get 422.

## D-005 Scores move in steps of 0.05 (Phase 1)
All weights are multiples of 5 (in hundredths), so every reachable total is a multiple of 5 and a score of exactly 39.99 or 69.99 cannot be produced by integer factors. The prompt's 39.99 and 69.99 cases are therefore tested on the integer classifier `classify_total(3999)` / `classify_total(6999)`, and end to end with the nearest reachable scores 39.95 and 69.95.

## D-006 Rollback counts as successful only after it is verified (Phase 1)
`deploy.py` exit code 1 means "verification failed and rollback succeeded". A rollback is called successful only if the restored version then passes the same `/health` verification; otherwise exit code 2. v1.1 merely printed a warning when post-rollback verification failed.

## D-007 `--dry-run` may read, never write (Phase 1)
`validate.py --dry-run` executes no check and records nothing. It reads the policy with one GET; `--risk-level` plans fully offline with no API call at all.

## D-008 Validation results are restricted to the change's policy (Phase 1)
A `check_name` outside the change's current policy is rejected with 422. (Phase 3 relaxes this only for validation runs explicitly recorded in `conventional` mode, the Experiment A baseline, which runs all six checks by design.)

## D-009 Risk factors are strict integers (Phase 1)
Pydantic's lax mode accepted `"50"` and `true` as factors. Factors are now `strict` integers (JSON numbers only). Flagged as a tightening in the Phase 1 PR.

## D-010 Jenkins state in script-binding variables (Phase 1)
Mutable statuses (risk level, approval, deployment, verification, rollback) are script-binding variables instead of `environment {}` entries, because declarative `environment` values cannot be reliably reassigned from a stage. All JSON goes through `scripts/fwctl.py`, which also removes the dependency on the Pipeline Utility Steps plugin (`readJSON`).

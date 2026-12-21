# Claude Code Master Prompt: BITS (Risk-Based Change Validation Framework)

Paste everything below the line into Claude Code, from the root of the `bits` repository. Put `CLAUDE.md` in the repo root first, and copy the implementation document to `docs/BITS_Pilani_MTech_Project_Implementation_Final_v1_1.docx`.

---

## Role and mission

You are the lead engineer on my BITS Pilani M.Tech (Software Systems) dissertation project: **Design and Development of a Risk-Based Automated Framework for Software Change Validation and Deployment Verification**. The repository is `bits`. A v1.1 prototype exists as a specification document at `docs/BITS_Pilani_MTech_Project_Implementation_Final_v1_1.docx` (source code in Part B, run guide in Part C, API reference in Part D, experiments in Part E, next-phase scope in Part F).

Your job: get the codebase to a correct, tested, demonstrable state, then build the Part F enhancements and the experiment harness so I can produce real empirical results for the dissertation. Read `CLAUDE.md` first. It holds the standing rules and domain invariants.

## How to work

1. Plan before coding. At the start of each phase, write a short plan (files to touch, tests to add, risks). Then execute.
2. One branch per phase (`phase-N-name`), small atomic commits, one PR per phase. Never push to `main`.
3. Tests first for every bug: write a failing test, fix, show it passes.
4. Run `pytest`, and `ruff` once configured, before every commit. Do not claim something works without running it.
5. Keep existing API paths and response shapes backward compatible. If you must break one, flag it in the PR.
6. Do not invent results. Benchmark numbers must come from actual runs of the harness. Never hardcode or fabricate metrics.
7. If something in the document is ambiguous or contradicts the code, trust the formula and the code's behavior, state the discrepancy in the PR, and fix the document-facing text.
8. Ask me a question only if you are truly blocked. Otherwise choose the sensible default, record it in `docs/DECISIONS.md`, and continue.
9. At the end of each phase, post a report: what changed, test counts before and after, what is deferred.

Proceed through the phases in order without waiting for approval between them, unless a phase says STOP.

---

## Phase 0: Recon and baseline

Goal: know exactly what is in the repo before changing anything.

1. Inspect the repo: `git log --oneline -20`, `git status`, list all files. Report what exists (code, docs, CI config, anything unexpected).
2. Read the full `.docx` (use `pandoc docs/*.docx -t markdown` or `python-docx`). Treat Parts A to F as the specification.
3. If the code from Part B is not yet in the repo, create it exactly as specified (directory tree in Part A, all `__init__.py` empty). The text extracted from the docx may show `│` where Python and shell need `|` (for example `str │ None` should be `str | None`, and `││ true` should be `|| true`). Check the raw docx XML if unsure and normalize.
4. Create a venv, install `requirements.txt`, run `pytest -v`. Record: Python version, test count, pass/fail.
5. Start both services and exercise every endpoint in Part D once with curl (create LOW, MEDIUM, HIGH changes from Part C steps 7 to 9, validate, deploy v2, rollback). Note anything that fails.
6. Write `docs/AUDIT.md` with your findings. It must confirm or refute each item in the "Known issues" section of `CLAUDE.md`, with evidence (command output).

Deliverable: `docs/AUDIT.md`, baseline commit, PR `phase-0-baseline`.

---

## Phase 1: Correctness and hardening

Fix these, each with a regression test. They were found in review of the v1.1 document.

### 1.1 Exact tier classification
Float math misclassifies boundary scores. Example: `calculate_risk(92, 56, 79, 27)` computes 69.99999999999999 and returns MEDIUM, but the exact score is 70.00 so it must be HIGH. About 212 of 3 million random inputs hit this at the 40 and 70 boundaries.

Fix: compute `total = impact*35 + complexity*25 + criticality*25 + history*15` as an integer. Classify with `total >= 7000` (HIGH) and `total >= 4000` (MEDIUM). Return `score = total / 100` rounded for display (use `Decimal` or `round(total / 100, 2)`). Move weights and thresholds into named constants (`WEIGHTS`, `THRESHOLDS`) so the experiment harness and docs can reference them.

Tests: parametrized boundary cases at exactly 39.99 (LOW), 40.00 (MEDIUM), 69.99 (MEDIUM), 70.00 (HIGH), 0, 100, plus the vector `(92,56,79,27)` and `(51,15,55,31)` for the 40.00 boundary. Add a property-style test (loop over a few hundred thousand seeded random inputs) asserting the tier matches pure integer arithmetic.

### 1.2 Wrong expected values in the docs
Sample MEDIUM change `(60,50,50,40)` scores **52.0**, not 51.5. Sample HIGH change `(95,90,95,90)` scores **93.0**, not 92.0. Add tests asserting the true values and correct them everywhere they appear (README, docs, comments).

### 1.3 Test suite honesty and isolation
- The suite has 12 tests, not 13. After your additions, update every "expected N passed" statement to the real number.
- Replace the module-level tempfile hack with `tests/conftest.py`: a fixture that gives every test its own temporary SQLite file (monkeypatch `app.main.DB_PATH` or make the path resolvable at call time), initializes the schema, and cleans up. Use `TestClient` as a context manager so the lifespan handler runs.
- Add missing coverage: reassess (with and without updated factors, 404, validation errors), invalid validation status (400), invalid payloads (422), foreign key enforcement (inserting a validation for a missing change fails at the DB level), pipeline history, validation history ordering, CSV content (header and row values), summary aggregation correctness, audit ordering.

### 1.3b Typed vocabularies
Replace free-form strings with `Literal`/`Enum` types: validation status, check names (the six names in the policy), pipeline statuses (`build_status`, `approval_status`, `deployment_status`, `verification_status`, `rollback_status`). Reject unknown values with 422. Reject a `check_name` that is not part of the change's policy.

### 1.4 `scripts/validate.py`
- On a failed check, print a one-line reason, record the failure, mark the remaining checks as `SKIPPED` with evidence "skipped after earlier failure", and exit with code 1. No raw traceback.
- Record `manual_approval` as `SKIPPED` with evidence "handled by pipeline approval gate" instead of silently continuing.
- Make the checks genuinely distinct. Register pytest markers in `pytest.ini` (`unit`, `integration`, `smoke`) and tag tests; select by marker instead of `-k` keyword matching. `expanded_smoke_tests` must be a real end-to-end smoke module (see Phase 3), not "run everything".
- Handle `pip check` failures from unrelated global packages by running inside the project venv, and print its output as evidence.
- Add `--dry-run` (print the plan, call nothing) and `--api-url` overriding `FRAMEWORK_URL`.

### 1.5 `scripts/deploy.py`
- Add a clear exit code contract: 0 success, 1 verification failed and rollback succeeded, 2 verification failed and rollback also failed.
- Verification should retry a few times with short backoff (configurable) before declaring failure, because a real service may take a moment to come up.
- Keep a bounded version history file (`data/version_history.txt`) in addition to the single backup, so repeated deploys and rollbacks are traceable.

### 1.6 Jenkinsfile
- The summary claims a Stage 2 lint and pre-check exists. It does not. Add a real "Environment Checks" stage (Python version, `ruff`, `compileall`) without running tests there.
- Create a venv in the workspace instead of `pip install` into the global interpreter.
- Replace hand-escaped `curl -d '...'` JSON strings with a helper that builds the payload via `writeJSON`/a small Python script, so quoting cannot break. Keep behavior the same.
- Support Windows agents (`isUnix()` branching to `bat`) since the project mentions IIS later.
- Record the pipeline run in a `post { always }` block exactly once, with correct statuses, instead of separate success and failure bodies.

### 1.7 Audit immutability
The document calls the audit trail immutable but nothing enforces it. Add SQLite triggers that `RAISE(ABORT)` on any UPDATE or DELETE of `audit`. Add a test that tries both and expects failure. Note: `ON DELETE CASCADE` on `changes` must not be able to delete audit rows (audit has no FK, keep it that way; document this).

### 1.8 Schema migrations
Introduce a `schema_version` table and ordered, idempotent migrations (`ALTER TABLE ... ADD COLUMN` guarded by `PRAGMA table_info`). All later phases add schema through this mechanism. Existing databases must upgrade in place.

### 1.9 Tooling
Add `ruff` config (`pyproject.toml`), a `Makefile` (or `tasks.py`) with `install`, `test`, `lint`, `run-api`, `run-sample`, and a `.env.example`. Update `.gitignore` (add `.venv/`, `.ruff_cache/`, `*.db-journal`, `results/` outputs that are generated).

Acceptance: all tests green, boundary and isolation tests present, scripts exit cleanly, Jenkinsfile lints (use `docker run jenkins/jenkinsfile-runner` or the declarative linter if available, otherwise do a careful manual review and say so).

---

## Phase 2: Enforce the policy (deployment gate)

Today the policy is advisory: nothing stops a deploy when checks failed or approval is missing. Make it enforceable.

1. New table `approvals` (id, change_id FK, approver, decision APPROVED/REJECTED, justification, created_at). Add endpoints:
   - `POST /api/changes/{id}/approvals` with `approver`, `decision`, `justification` (required for REJECTED).
   - `GET /api/changes/{id}/approvals`
2. New endpoint `GET /api/changes/{id}/gate` returning `{allowed: bool, risk_level, required: [...], passed: [...], failed: [...], missing: [...], approval: {...}|null}`.
   Rule: every required check (except `manual_approval`) must have its **latest** validation result equal to PASSED, and for HIGH changes the latest approval must be APPROVED.
3. Reassessing a change that moves it to a higher tier invalidates earlier results for checks the new tier adds, and writes an audit event `RISK_REASSESSED` containing old and new score and tier. If the tier does not change, prior results stay valid.
4. `scripts/deploy.py deploy` takes `--change-id` and refuses to deploy (exit code 3) when the gate says `allowed: false`. Add `--force` only if it writes a loud `GATE_OVERRIDDEN` audit event with a required `--reason`.
5. Jenkins "Manual Approval" stage records the approver (`input` supports `submitterParameter`) and justification through the approvals endpoint. Add a "Gate Check" stage before Deployment.
6. Tests: gate allowed/denied matrices for all three tiers, stale results after reassess, rejected approval, override audit event.

---

## Phase 3: Instrumentation and fault injection (prerequisite for experiments)

The metrics in Part E (validation time, checks executed, failures detected, rollback attempts) are not currently captured. Add them.

1. Migrations: `validations.duration_ms`, `pipeline_runs.duration_ms`, new `experiment_runs` table (id, experiment ENUM A/B/C, run_label, change_id FK, risk_level, started_at, finished_at, checks_planned, checks_executed, validation_ms, validation_outcome, deploy_attempted, deploy_succeeded, verification_failed, rollback_attempted, rollback_succeeded, notes). Index by `change_id`, `experiment`, `run_label`.
2. `scripts/validate.py` measures wall-clock per check and total, posts `duration_ms`, and supports `--mode risk-based` (default, policy-driven) and `--mode conventional` (runs the full suite of all six checks for every change, the Experiment A baseline). `--mode` must be recorded on the validation run.
3. Dedicated test modules (this replaces keyword filtering, as planned in Part F): `tests/integration/` and `tests/smoke/` with real, non-overlapping tests. Smoke tests start the sample app on an ephemeral port in a subprocess and hit `/` and `/health`.
4. Fault injection in `sample_app/main.py`, controlled by env var `FAULT_MODE` and by special versions: `bad-health` (reports `status: DOWN`), `bad-version` (reports a different version than requested), `slow` (delays the response past the verification timeout), `crash` (HTTP 500). Default behavior is unchanged. Document each mode.
5. Defect injection for the validation side: a way to make a chosen check fail deterministically (e.g. env var `INJECT_FAILURE=integration_tests` read by `validate.py`, clearly marked as test-only) so "failed changes detected" can be measured with known ground truth.
6. `GET /api/reports/summary` extended with averages (validation time per tier, checks per tier) and `GET /api/reports/experiments` aggregating `experiment_runs`.

---

## Phase 4: Experiment harness (Experiments A, B, C)

Build `scripts/benchmark.py` and a `results/` output convention.

Design:
- Inputs: `--runs N` (default 30 per tier), `--seed`, `--experiments A,B,C`, `--defect-rate` (fraction of changes with an injected defect, per tier), `--fault-rate` (fraction of deployments with an injected deployment fault), `--out results/<timestamp>/`.
- Generate a reproducible synthetic workload: changes spread across LOW, MEDIUM, HIGH tiers with realistic factor distributions, seeded. Use the **same** change set for A, B and C so comparisons are paired.
- Experiment A (conventional): full validation for every change, deploy without post-deployment verification or rollback.
- Experiment B (risk-based): policy-driven validation, deploy without verification or rollback.
- Experiment C (risk-based + verification + auto-rollback): full proposed system with fault injection active.
- Automate HIGH-tier approval in the harness by posting an approval (record approver `benchmark-bot`), since there is no human in the loop.
- Record everything through the real API into `experiment_runs`, not a side channel. The harness is a client of the framework.

Outputs (`results/<timestamp>/`):
- `raw_runs.csv` (one row per change per experiment)
- `summary.csv` with the Part E metrics per experiment and per tier: average validation time (s), checks executed, failed changes detected, deployment success rate (%), verification failures, rollback attempts
- Validation Time Reduction (%) = ((Baseline − Proposed) / Baseline) × 100, computed for B vs A and C vs A, overall and per tier
- Deployment Success Rate (%) = successful deployments / total attempts × 100
- Statistics: mean, standard deviation, 95% confidence interval, and a paired significance test (paired t-test or Wilcoxon; justify the choice in `docs/EVALUATION.md`). Use `scipy` only if justified; otherwise implement with the standard library.
- Charts as PNG (matplotlib is acceptable as a dev-only dependency): validation time by tier per experiment, checks executed, deployment success rate, rollback counts.
- `defects.csv`: ground-truth injected defects versus detected, giving detection rate (recall) per experiment. This is the honest check that risk-based selection does not miss defects; report missed defects explicitly even if the number is unflattering.

Add `make benchmark` and a `--quick` mode (small N) used in CI. Tests for the harness: determinism under a fixed seed, formula correctness against hand-computed values, CSV schema.

Do **not** present any benchmark number in docs until it was produced by a real run, and always store the seed and command used next to it.

---

## Phase 5: Security and approver identity

1. API key authentication (header `X-API-Key`) with keys stored hashed (SHA-256 with a per-key salt is acceptable here; note bcrypt/argon2 as the production choice). Keys managed by `scripts/manage_keys.py` (create, list, revoke). Alternative: JWT via `PyJWT`, if you judge it better, record the reasoning in `docs/DECISIONS.md`.
2. Roles: `submitter` (create changes, record validations/pipelines), `approver` (create approvals), `admin` (keys, overrides, exports). Enforce with a FastAPI dependency. Health endpoints stay public.
3. Approver identity comes from the authenticated principal, not from the request body. Store `approver`, `justification`, `created_at` (already in Phase 2) and the key id used.
4. Audit events record the actor.
5. Rate limiting on write endpoints (simple in-memory token bucket is enough for the prototype; document the limit).
6. Input hardening: length limits on free-text fields, CSV export protected against formula injection (prefix cells starting with `=`, `+`, `-`, `@` with a single quote).
7. `AUTH_ENABLED` env var (default true in app code, false only in the explicit dev profile) so tests and local demos stay easy. Tests must cover 401, 403 and happy paths for each role.

---

## Phase 6: Dashboard

A lightweight, dependency-free dashboard served by the framework itself at `/dashboard` (static HTML, vanilla JS, and CSS; no build toolchain; Chart.js from a pinned CDN version is acceptable, or inline SVG).

Views:
- Change queue: id, title, tier badge, score, latest gate status, created time; filter by tier; sort.
- Change detail: factor breakdown (a bar per weighted contribution), required versus executed checks with evidence expanders, approvals, pipeline run timeline, audit trail.
- Overview: risk distribution, validation pass/fail, deployment verification results, rollback count, and (if experiment data exists) validation time per experiment.
- Auto-refresh every 10 seconds, with a visible "last updated" time.
- Handles auth (prompt for API key, keep in memory only, not localStorage).
- Works on a laptop and a phone width, supports light and dark mode, and is accessible (semantic HTML, contrast, keyboard navigation).

Add the read-only API endpoints it needs (paginated `GET /api/changes?risk_level=&page=&page_size=`, gate and breakdown included). Keep list responses backward compatible by adding query parameters, not changing defaults. Test the endpoints; for the page itself, add a smoke test that it is served and contains the expected root element.

---

## Phase 7: Deployment adapters

Replace the hardcoded version-file simulation with an adapter interface in `scripts/adapters/`:

```python
class DeploymentAdapter(Protocol):
    def current_version(self) -> str: ...
    def deploy(self, version: str) -> None: ...
    def verify(self, version: str) -> VerificationResult: ...
    def rollback(self) -> None: ...
```

Implementations:
1. `LocalVersionFileAdapter`: the existing behavior, refactored behind the interface.
2. `ArtifactDirectoryAdapter`: deploys by switching a `current` symlink or directory pointer between versioned artifact folders under `artifacts/<version>/` (use a junction or copy fallback on Windows). The sample app serves the version found in the active artifact.
3. `IISStagingAdapter`: deploys a packaged artifact to an IIS staging site using PowerShell (`WebAdministration`/`appcmd`), verifies over HTTP, and rolls back by re-pointing to the previous physical path. IIS is not available in CI, so: isolate all shell calls behind a small `CommandRunner` interface, unit test the adapter with a fake runner that records commands, and mark real-IIS tests `@pytest.mark.iis` (skipped by default). Document the manual verification steps for a real Windows host in `docs/IIS_STAGING.md`.

Select via `--adapter local|artifact|iis` or `DEPLOY_ADAPTER`. All adapters share the same retry, exit-code and audit behavior. Add adapter contract tests that run against every non-IIS adapter.

---

## Phase 8: Documentation and dissertation artifacts

Generate these into `docs/` (Markdown, with Mermaid diagrams so they render on GitHub):

1. `README.md`: what it is, quick start, run guide matching Part C, all commands tested by you, corrected expected scores and test counts, environment variables table, troubleshooting.
2. `docs/ARCHITECTURE.md`: component diagram, sequence diagrams for (a) change registration to policy, (b) risk-based validation, (c) HIGH-risk approval gate, (d) deploy, verify and rollback, and the deployment diagram for Jenkins plus two services.
3. `docs/DATABASE.md`: ER diagram and a table dictionary generated from the real schema (script it so it cannot drift), plus the migration history.
4. `docs/API.md`: generated from the live OpenAPI schema (`app.openapi()`), with example curl requests for each endpoint, including the Phase 2 and 5 additions.
5. `docs/EVALUATION.md`: experimental design (A, B, C), threats to validity (synthetic workload, injected faults, single-host environment, small N), metric definitions and formulas, statistical method, and a results section filled **only** from real `results/` runs, with the seed and command shown.
6. `docs/DELIVERABLES.md`: map each item of the Final Project Deliverables Checklist in the source document to the file(s) and test(s) that satisfy it, with status.
7. `docs/DECISIONS.md`: running log of design decisions and discrepancies resolved.
8. `docs/LIMITATIONS.md`: honest list of what remains simplified (SQLite, single node, local deployment simulation, synthetic data).

---

## Phase 9: CI and quality gates

- GitHub Actions workflow: matrix on Python 3.11 and 3.12, install, `ruff check`, `ruff format --check`, `mypy app scripts`, `pytest` with coverage (fail under a threshold you justify, start around 85%), then the `--quick` benchmark smoke run. Cache pip.
- Keep the Jenkinsfile as the project's primary CI/CD artifact (it is a dissertation deliverable). The GitHub workflow is additional.
- Optional: `Dockerfile` and `docker-compose.yml` running the framework, sample app and a Jenkins-less demo script, if it can be done cleanly.
- Add a `CONTRIBUTING.md` section on the phase/branch workflow.

---

## Final acceptance checklist

Before declaring the project done, verify and report on each:

- [ ] `pytest` passes from a clean clone with a fresh venv; the reported test count matches the docs
- [ ] Boundary scores 40.00 and 70.00 classify correctly; documented sample scores are 20.0, 52.0, 93.0
- [ ] A HIGH change cannot be deployed without latest-PASSED checks and an APPROVED decision
- [ ] A broken deployment (each fault mode) triggers rollback and the framework records it
- [ ] The audit table rejects UPDATE and DELETE
- [ ] `make benchmark` reproduces the same `summary.csv` for the same seed
- [ ] Every number in `docs/EVALUATION.md` traces to a file in `results/`
- [ ] Dashboard loads, shows real data, and respects auth
- [ ] Jenkinsfile runs end to end locally against both services (describe how you verified; if you could not run Jenkins, say exactly what was and was not verified)
- [ ] `docs/DELIVERABLES.md` shows every checklist item satisfied or explicitly deferred with a reason

## Start now

Begin with Phase 0. Show me the `docs/AUDIT.md` summary and your Phase 1 plan, then continue through the phases. At the end, give me a single summary table: phase, PR link, tests before and after, open items.

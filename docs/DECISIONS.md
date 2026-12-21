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

## D-011 Gate semantics (Phase 2)
`GET /api/changes/{id}/gate`: for every required check except `manual_approval`, the latest *valid* result decides. FAILED goes to `failed`; no result or a latest SKIPPED goes to `missing` (a skipped check did not run, so it cannot vouch for the change). HIGH changes also need the latest valid approval to be APPROVED. The response adds `approval_required` and human-readable `reasons` to the fields the prompt lists.

## D-012 Invalidation on a tier increase (Phase 2)
When a reassessment raises the tier, results for the checks the new tier *adds* get `invalidated_at` (a column on `validations`; the rows are kept, not deleted). Moving into HIGH adds `manual_approval`, so earlier approvals are invalidated too. Lowering the tier or staying in it invalidates nothing. The audit event `RISK_REASSESSED` now carries JSON details (old/new score and tier, invalidated checks); the old `Score=..; Level=..` text was replaced, which only affects the free-text `details` field.

## D-013 `deploy.py --change-id` is optional (Phase 2)
To keep the Part C run guide working (`deploy.py deploy --version v2 --url ...`), `--change-id` is optional and its absence prints "gate not checked". Jenkins always passes it, and also runs a separate Gate Check stage. The gate fails closed: if the API cannot be reached, the deploy is refused (exit 3). `--force` requires `--reason` and records `GATE_OVERRIDDEN` through `POST /api/changes/{id}/gate-overrides` *before* deploying; if that record cannot be written, the deploy is refused.

## D-014 Jenkins free text through environment variables (Phase 2)
The approval justification is typed by a human, so it is passed to `fwctl.py approve` via `withEnv` (`APPROVAL_APPROVER`, `APPROVAL_JUSTIFICATION`) and never interpolated into a shell command.

## D-015 Fault injection by special version name (Phase 3)
Besides `FAULT_MODE`, a deployed version ending in `-fault-<mode>` (e.g. `v2-fault-crash`) activates that fault. This lets the harness "release" a faulty build and roll it back without restarting the sample app, which is how real bad releases behave. Unknown mode names are ignored, so the default behaviour cannot change by accident.

## D-016 Injected validation failures run the check first (Phase 3)
`INJECT_FAILURE` / `--inject-failure` (test-only) still executes the named check, then marks it FAILED with evidence starting `[TEST-ONLY INJECTED FAILURE]`. Running it keeps the measured validation time realistic. A defect injected into a check the plan does not include is, correctly, *not* detected: that is the ground truth the detection-rate metric needs.

## D-017 Validation-time averages group by runner invocation (Phase 3)
`validate.py` stamps every row of one invocation with the same `run_id` and `mode`. `/api/reports/summary` averages the per-run sums of `duration_ms` and executed (non-SKIPPED) checks, grouped by the change's *current* tier. Rows without a `run_id` (manual API posts, v1.1 data) are excluded.

## D-018 Extra experiment_runs columns (Phase 3)
Beyond the fields the prompt lists, `experiment_runs` stores `injected_defect`, `defect_detected`, `injected_fault`, `service_healthy_after` and `deploy_ms`. They carry the ground truth needed for the detection-rate and stability metrics, so the report never has to infer them.

## D-019 Conventional mode may record checks outside the policy (Phase 3)
Experiment A runs all six checks for every change. Validation rows posted with `mode: "conventional"` may therefore name checks outside the change's tier; all other rows are still restricted (D-008). The gate only reads the checks the policy requires, so extra conventional results cannot open or close it.

## D-020 `deploy.py --skip-verify` (Phase 3)
Experiments A and B "deploy without post-deployment verification or rollback". `--skip-verify` does exactly that (and logs `UNVERIFIED` in the version history). It exists for the baseline; Jenkins never uses it.

## D-021 `summary.csv` holds only deterministic metrics (Phase 4)
The prompt asks that `make benchmark` reproduce the same `summary.csv` for the same seed, and also lists average validation time among its metrics. Wall-clock times cannot be bit-for-bit reproducible. So `summary.csv` holds every outcome metric (checks executed, failures detected, deployment success, verification failures, rollbacks, end state, defect detection), which *is* identical for a given seed (asserted by `test_outputs_schema_and_determinism`), and the timing statistics live in `timing.csv` and `comparison.csv`. `report.md` shows both.

## D-022 Two deployment success rates (Phase 4)
Part E defines Deployment Success Rate as successful deployments / attempts. "Successful" is measured by an **independent oracle**: after the pipeline finishes, the harness probes `/health` once and the deployment counts only if the target is UP and serving the new version. Without verification (A, B) the pipeline itself *believes* every deployment succeeded, so `summary.csv` also reports `pipeline_reported_success_rate_pct` and `silent_bad_deployments` (reported success, actually unhealthy). This keeps the comparison honest: rollback does not make a bad release succeed, it prevents a broken end state.

## D-023 Experiments are interleaved per change (Phase 4)
For each change the harness runs A, then B, then C before moving to the next change, resetting the target in between. Machine-load drift during a long run therefore affects the three experiments equally, which matters because the comparison is paired by change.

## D-024 Defect and fault model (Phase 4)
Exactly `round(rate x runs)` changes per tier receive a validation defect and, independently, a deployment fault (separate seeded streams). The check that would catch a defect is drawn with fixed weights (unit 0.35, integration 0.25, dependency 0.15, smoke 0.15, configuration 0.10). Faults are drawn uniformly from the four sample-app modes. These are assumptions of a synthetic workload and are listed as threats to validity in `docs/EVALUATION.md`.

## D-025 The evidence run is committed (Phase 4)
`results/` is git-ignored for ad-hoc runs. The run that `docs/EVALUATION.md` quotes is force-added (CSV, PNG, `report.md`, `manifest.json`; not its `state/` database or logs), so every number in the evaluation traces to a committed file with its seed and command.

## D-026 The benchmark runs from a pinned worktree (Phase 4)
The long run was executed from a separate `git worktree` at the Phase 4 commit, because the validation checks execute this repository's own test suite: running from the working tree while later phases were being written would have changed the code under measurement. The commit is recorded in `manifest.json`.

## D-027 API keys rather than JWT (Phase 5)
The callers are machines (Jenkins, scripts, the harness) plus a dashboard user who pastes a key. API keys fit that: no identity provider or token-refresh flow is needed, revocation is immediate (one row), and the key id gives a stable principal for the audit trail. JWT would add signing-key management and leaves revocation needing a deny list. Keys are `bits_<key_id>_<secret>` with 192 bits of randomness; the database stores `key_id`, a per-key 128-bit salt and `sha256(salt + secret)`, compared with `hmac.compare_digest`. Because the secrets are random and long, a fast hash is acceptable for this prototype; production should use argon2id or bcrypt and keep keys in a secrets manager.

## D-028 Approver identity and `on_behalf_of` (Phase 5)
With authentication on, the approver stored on an approval is always the authenticated key's name, and `key_id` is stored alongside. A different name in the body is not discarded silently but kept in `on_behalf_of`, for service principals that relay a human decision (Jenkins records its `submitterParameter` user there). The gate only looks at the decision, so `on_behalf_of` cannot be used to impersonate an approver.

## D-029 Development profile and public endpoints (Phase 5)
`AUTH_ENABLED` defaults to true in the code. `false` is the explicit development profile (`make run-api-dev`, the test suite): requests act as `dev-unauthenticated` with admin rights, and approvals then need a body `approver` as in v1.1. Public endpoints: `/`, `/api/health`, and FastAPI's `/docs` and `/openapi.json` (documentation only; no data).

## D-030 Audit actor through a context variable (Phase 5)
The auth dependency is `async`, so the `ContextVar` it sets is copied into the threadpool that runs the synchronous route, and `audit_event()` reads the actor from it without every repository function gaining an `actor` parameter. Writes outside a request (key management) pass the actor explicitly.

## D-031 Paging is opt-in on `GET /api/changes` (Phase 6)
Without `page`/`page_size` the endpoint returns the plain v1.1 list (newest first), optionally filtered by `risk_level` and ordered by `sort`/`order`. Only when a page parameter is present does it return the envelope `{items, page, page_size, total, pages}`, whose items also carry `gate` (allowed, reasons) and `breakdown`. Defaults are unchanged, so existing clients are unaffected. `sort` is a closed `Literal` mapped to fixed SQL, so it cannot inject.

## D-032 Inline SVG instead of Chart.js (Phase 6)
The dashboard charts are horizontal bars rendered as inline SVG by about 40 lines of JavaScript, each with a `<title>` hover tooltip and a "Show as table" fallback. That keeps the page free of third-party code (no CDN, no supply-chain or CSP concern) and works offline. Colours follow the validated reference palette: tiers on an ordinal blue ramp, pass/fail in status colours always paired with an icon and a text label, experiments in categorical slots 1 to 3; light and dark are separately chosen values.

## D-033 The dashboard page is public; its data is not (Phase 6)
`/dashboard/` is static HTML, CSS and JS with no data in it, so it is served without authentication. Every data call goes to the API with the key the user types; the key lives in a JavaScript variable only (no `localStorage`, no cookie), so a reload forgets it. A 401 brings the key form back.

## D-034 Exit code 4: deployment not applied (Phase 7)
With real targets the *switch* itself can fail (artifact missing, IIS access denied). That is different from "deployed, verification failed": nothing was activated, so there is nothing to roll back. `deploy.py` returns 4 in that case (and `package` returns 4 when it cannot create an artifact). Codes 0 to 3 keep their meaning for every adapter.

## D-035 Adapter responsibilities (Phase 7)
An adapter only activates a version, reports the active version, verifies (all adapters share `HttpVerifier`) and re-activates the previous version. Retries, exit codes, the bounded version history and the gate stay in `deploy.py`, so they are identical across adapters, and the contract tests run the same scenarios against every non-IIS adapter. The local adapter keeps the v1.1 files (`VERSION_FILE`, `BACKUP_FILE`) and is the default, so the Part C run guide is unchanged.

## D-036 Artifact pointer and previous-release marker (Phase 7)
The artifact adapter switches `artifacts/current` with an atomic `os.replace` of a temporary relative symlink. On Windows without symlink rights it falls back to a directory junction (`mklink /J`), then to a copy. The release that was active before the last switch is stored in `artifacts/.previous`; rollback swaps the two, so repeated rollbacks alternate like the local adapter's backup file. Releases are never deleted by the adapter.

## D-037 IIS adapter is unit-tested, not integration-tested here (Phase 7)
No Windows/IIS host was available. All PowerShell goes through `CommandRunner`; the unit tests check the exact commands, quoting, error propagation, rollback and shared exit codes with a fake. A real round trip is the opt-in `@pytest.mark.iis` test (`RUN_IIS_TESTS=1`) and the manual procedure in `docs/IIS_STAGING.md`. Site and pool names are restricted to a safe character set and every value is passed as an escaped single-quoted PowerShell literal.

## D-038 Coverage gate at 85% (Phase 9)
Measured total coverage is about 89% (`pytest --cov`). The gap is mostly code that *is* exercised but in a subprocess, which in-process coverage cannot see: the smoke tests drive `deploy.py`, `fwctl.py`, `validate.py` and uvicorn as real processes, and the benchmark CLI (`scripts/benchmark.py main`, `scripts/_services.py`) runs in the separate `benchmark --quick` CI job. `scripts/charts.py` is excluded (rendering is checked by looking at the PNGs). 85% leaves a small margin for platform differences without letting real untested logic in.

## D-039 CI matrix includes Python 3.9 (Phase 9)
The plan asks for 3.11 and 3.12. 3.9 is added because local development ran on it (D-001); keeping it in CI protects the compatibility rules (no PEP 604 unions in Pydantic models, no parenthesised `with`).

## D-040 Docker files are provided but were not built here (Phase 9)
`Dockerfile` (one image, non-root user) and `docker-compose.yml` (framework, sample app, one-shot demo sharing a volume for the version file) follow the documented run guide, but Docker is not installed on the development machine, so they have not been built or run. The demo uses the development profile (`AUTH_ENABLED=false`) and is not a deployment recipe.

## D-041 The Python project stays the backend; the console is `frontend/` (Phase 10)
The request was to keep the project as the backend and build a frontend to test it. The repository layout is unchanged (Jenkins, scripts, tests and docs depend on `app/`, `scripts/`, `sample_app/` at the root); the frontend lives in `frontend/` as a separate React 18 + TypeScript + Vite app with its own tests (Vitest, Testing Library). It talks only to the HTTP API: in development through Vite's proxy (same origin, no CORS), and once built (`npm run build`) it is served by the API at `/console`. `CORS_ORIGINS` exists for hosting it elsewhere. The earlier `/dashboard` stays as the dependency-free read-only view; the console is the interactive test tool. React was chosen over vanilla JS here because the console is form-heavy and stateful (keyring, job polling, scenario runner); it adds a Node toolchain only for the frontend.

## D-042 Jobs run the real scripts, as the caller, and are off by default (Phase 10)
To test the framework rather than a mock of it, the console triggers `validate.py` and `deploy.py` through `POST /api/jobs`. The API runs them in a subprocess with the caller's own API key and points them back at itself, so they behave exactly as they do under Jenkins (same checks, gate, exit codes and audit actor). Because this executes commands, it is disabled unless `JOBS_ENABLED=true`; arguments are fixed lists (no shell) and every user value is an enum, integer or validated version name; one worker runs jobs sequentially (one shared target); forcing past the gate needs an admin key. Job records are in memory; the durable record is what the scripts write. The caller's key is held in the subprocess environment only while the job runs.

## D-043 Scenarios as executable claims (Phase 10)
The console's Scenarios page encodes the framework's claims as step lists with one expectation each (`frontend/src/scenarios.ts`): exact 70.00 boundary, LOW happy path, HIGH blocked until approved, faulty release rolled back, defect detection by tier, tier raise invalidates results. They are plain async functions over the API client, so they are unit-tested with a fake server and run unchanged against a live stack.

## D-044 The console on GitHub Pages talks to a local backend (Phase 10)
GitHub Pages hosts static files only, so the hosted console (`https://githavoc.github.io/`, from the `gitHAVOC.github.io` user-site repository, built with `npm run build:site`; a `/BITS/` build also exists on this repository's `gh-pages` branch) is the frontend alone. It is built in a `pages` mode (`base=/BITS/`, `VITE_API_BASE=http://127.0.0.1:8000`), and the backend URL can be changed on the Connection page (stored in `localStorage`: it is a URL, never a key; keys stay in memory). The backend allows the Pages origin through `CORS_ORIGINS` (default in `scripts/dev_stack.py`) and answers Chrome's Private Network Access preflight (`Access-Control-Allow-Private-Network: true`) only for allowed origins. Nothing is exposed publicly: the browser on the user's own machine calls the user's own backend. Safari blocks https-to-`http://127.0.0.1` calls, which is documented; the backend-served `/console` works everywhere. The `gh-pages` branch holds generated files only and is force-replaced by `.github/workflows/pages.yml` on each publish; it shares no history with the code branches.

## D-045 Public demo API on Render (Phase 10)
At the owner's request the backend is hosted so the github.io console works without anything running locally: a Render web service (`bits-api`, free plan, Oregon) built from `gitHAVOC/BITS` branch `phase-10-console` (`render.yaml`; `scripts/serve.py` runs the API plus the in-container sample app). Profile chosen by the owner: open demo, no API keys, jobs on, writes rate limited (120/min per client), CORS limited to `https://githavoc.github.io`. Consequences: anyone with the link can register changes and trigger the fixed validate/deploy jobs; data is ephemeral (SQLite on the container disk); the service sleeps when idle. Render's fresh install pulled Starlette 1.x, whose CORS middleware has a native `allow_private_network` option and rejects private-network preflights without it; `app/main.py` now detects and uses it, and the smoke test asserts the security property (a disallowed origin is never granted `allow-origin`) instead of a header that differs between versions. The hosted console then passed all six scenarios against the Render API.

## D-046 First release is 1.0.0 (2026-12-22)
At the owner's request the whole project is released as version 1.0.0 (`pyproject.toml`, `APP_VERSION`, `frontend/package.json`) and tagged `v1.0.0`, with `main` fast-forwarded to the finished phase branch. The interim `1.2.0` used during development (Phase 1 bumped the spec's 1.1.0) is retired: the specification's "v1.1" is a document revision, and this is the first versioned release of the software. Fast-forwarding `main` skips the per-phase pull requests described in CLAUDE.md; the phase branches and their PR texts (`docs/prs/`) remain as the review record.

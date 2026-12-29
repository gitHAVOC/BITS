# Risk-Based Change Validation Framework

BITS Pilani M.Tech (Software Systems) dissertation project: *Design and Development of a
Risk-Based Automated Framework for Software Change Validation and Deployment Verification*.

A FastAPI + SQLite service registers software changes, scores their risk with a weighted
formula, maps the tier to a validation policy, runs only the checks that tier requires,
verifies deployments over HTTP and rolls back automatically on failure. Jenkins orchestrates
the pipeline.

## Version 2

[Configuration, Jenkins staging, evidence and the 63-run study](docs/V2.md) · [Live console](https://githavoc.github.io/) · [V1 source backup](https://github.com/gitHAVOC/BITS/tree/backup/v1-6ad517b)

The v2 policy combines risk tier and change type. Historical results and phase notes below describe v1 where indicated. Use the v2 guide for current staging instructions.

## Quick start

```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt  # or: make install
pytest                                                   # expected: 326 passed, 1 skipped
```

Python 3.9 to 3.12 are supported (see `docs/DECISIONS.md` D-001).

## Authentication

The API requires an `X-API-Key` header on everything except `/`, `/api/health` and the
OpenAPI docs. Keys are created with a CLI that writes to the framework database; only a
salted SHA-256 hash is stored.

```bash
python scripts/manage_keys.py create --name alice --role submitter   # prints the key once
python scripts/manage_keys.py create --name bob --role approver
python scripts/manage_keys.py list
python scripts/manage_keys.py revoke <key_id>
export FRAMEWORK_API_KEY=bits_...   # the scripts send this as X-API-Key
```

| Role | May |
|---|---|
| submitter | register and reassess changes, record validations, pipeline and experiment runs, read |
| approver | record approvals (the approver is the key's name, never a name in the body), read |
| admin | everything, including gate overrides and the CSV export |

Writes are rate limited per key (`RATE_LIMIT_PER_MINUTE`, default 120, HTTP 429 with
`Retry-After`). For a local demo, the **development profile** turns authentication off:
`AUTH_ENABLED=false` (`make run-api-dev`). Every audit event records its `actor`.

## Run guide

Run both services from the repository root so they share `data/`. The commands below use
the development profile; with authentication on, add `-H "X-API-Key: $FRAMEWORK_API_KEY"` to
each curl call and export `FRAMEWORK_API_KEY` for the scripts.

```bash
# Terminal 1: framework API (Swagger UI at http://127.0.0.1:8000/docs)
AUTH_ENABLED=false uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload   # or: make run-api-dev

# Terminal 2: sample application (http://127.0.0.1:9000/health)
uvicorn sample_app.main:app --host 127.0.0.1 --port 9000          # or: make run-sample
```

Register sample changes (expected scores are the true formula values):

```bash
# LOW: expected score 20.0
curl -X POST http://127.0.0.1:8000/api/changes -H "Content-Type: application/json" \
  -d '{"title":"Update application header","description":"Minor UI modification","impact":20,"complexity":20,"criticality":20,"history":20}'

# MEDIUM: expected score 52.0  (60*.35 + 50*.25 + 50*.25 + 40*.15)
curl -X POST http://127.0.0.1:8000/api/changes -H "Content-Type: application/json" \
  -d '{"title":"Modify payment validation","description":"Update payment processing validation","impact":60,"complexity":50,"criticality":50,"history":40}'

# HIGH: expected score 93.0  (95*.35 + 90*.25 + 95*.25 + 90*.15)
curl -X POST http://127.0.0.1:8000/api/changes -H "Content-Type: application/json" \
  -d '{"title":"Modify booking service","description":"Major change to critical booking functionality","impact":95,"complexity":90,"criticality":95,"history":90}'
```

Validate, deploy, roll back:

```bash
python scripts/validate.py --change-id 1             # runs only the LOW-tier checks
python scripts/validate.py --change-id 3 --dry-run   # print the plan, run nothing
python scripts/deploy.py deploy --version v2 --url http://127.0.0.1:9000
python scripts/deploy.py verify --url http://127.0.0.1:9000
python scripts/deploy.py rollback --url http://127.0.0.1:9000
make run-flow                                        # all of the above in one go
```

## Test console (frontend)

The Python project is the **backend**. `frontend/` is a separate React + TypeScript app for
testing the framework interactively: register changes with a live risk preview (computed by
the backend's own engine), run the real `validate.py` and `deploy.py` as jobs, inject test
defects and faulty releases, approve, check and override the gate, roll back, record pipeline
runs, read the audit trail, and run six end-to-end **scenarios** that check the framework's
claims (exact 70.00 boundary, LOW happy path, HIGH blocked until approved, faulty release
rolled back, defect detection by tier, tier raise invalidates results).

```bash
make console-install          # once: npm ci in frontend/ (Node 20.19+ or 22.12+)
make console-stack            # terminal 1: API :8000 (JOBS_ENABLED=true, auth off) + sample app :9000
make console-dev              # terminal 2: http://127.0.0.1:5173 (proxies /api to :8000)
# or build once and let the API serve it:
make console-build            # then open http://127.0.0.1:8000/console
make console-test             # typecheck + Vitest
```

**Hosted (no local setup):** the console is at <https://githavoc.github.io/> (built from
`frontend/`, published in the [`gitHAVOC.github.io`](https://github.com/gitHAVOC/gitHAVOC.github.io)
repository) and talks to the public demo API at <https://bits-api-production.up.railway.app>. Railway deploys from `main` and runs `python scripts/serve.py` on port 8000 to start the API and sample target. The Railway console requires sign-in. Admins can publish policies, approvers can decide approvals and submitters can register changes and run validations. For hosted logins use independent random 192-bit tokens. Set AUTH_ENABLED=true and BITS_&lt;ROLE&gt;_SHA256 to the hex digest of SHA-256 over the lowercase username followed by its token, using uppercase role names in variable names. Rotate a login by replacing its digest and redeploying. Railway keeps the SQLite database and target version files on the bits-data volume across redeploys. The Render blueprint is an alternate deployment. To point the console at a backend on your own machine,
enter `http://127.0.0.1:8000` on its Connection page and run `make console-stack` (Chrome,
Firefox or Edge; Safari blocks public pages from calling `127.0.0.1`).

With authentication on (`make console-stack-auth`), create keys with
`scripts/manage_keys.py` and add them on the console's Connection page (kept in memory
only). Add an approver key too so the HIGH scenario can approve.

**Jobs execute commands on the server**, so they are off unless the API runs with
`JOBS_ENABLED=true`. Use them on a local or test machine only. Every job runs the script as
the caller (with the caller's key), so results and audit events are attributed exactly as
they would be from Jenkins.

## Dashboard

Open <http://127.0.0.1:8000/dashboard> while the API runs: change queue (filter by tier,
sort, gate status), change detail (factor contributions, required checks with evidence,
approvals, pipeline timeline, audit trail) and an overview (risk distribution, validation
results, verification and rollbacks, validation time per experiment). It refreshes every
10 seconds. With authentication on it asks for an API key and keeps it in memory only.

## Deployment gate (policy enforcement)

A change may be deployed only when every required check (except `manual_approval`) has a
latest PASSED result and, for HIGH changes, the latest approval is APPROVED.

```bash
curl http://127.0.0.1:8000/api/changes/3/gate                       # allowed, passed, failed, missing, reasons
curl -X POST http://127.0.0.1:8000/api/changes/3/approvals -H "Content-Type: application/json" \
  -d '{"approver":"alice","decision":"APPROVED","justification":"CAB approved"}'
python scripts/deploy.py deploy --change-id 3 --version v2 --url http://127.0.0.1:9000   # exit 3 if closed
python scripts/deploy.py deploy --change-id 3 --force --reason "Sev1 hotfix" ...       # audited override
```

Raising a change's tier through `/reassess` invalidates earlier results for the checks the new
tier adds (and earlier approvals when it becomes HIGH).

## Risk model

`score = impact*0.35 + complexity*0.25 + criticality*0.25 + history*0.15`, each factor an
integer 0 to 100. Tiers: `>= 70` HIGH, `>= 40` MEDIUM, otherwise LOW. Classification uses the
exact integer total `impact*35 + complexity*25 + criticality*25 + history*15` (hundredths of a
point), so 40.00 and 70.00 are classified exactly (`app/risk.py`, constants `WEIGHTS` and
`THRESHOLDS`).

| Tier | Required checks |
|---|---|
| LOW | unit_tests, configuration_validation |
| MEDIUM | LOW + dependency_validation, integration_tests |
| HIGH | MEDIUM + expanded_smoke_tests, manual_approval |

## Validation checks

| Check | Command (run in the project venv) |
|---|---|
| unit_tests | `pytest -m unit` (`tests/unit/`) |
| configuration_validation | `python -m compileall app sample_app scripts tests` |
| dependency_validation | `pip check` |
| integration_tests | `pytest -m integration` (`tests/integration/`) |
| expanded_smoke_tests | `pytest -m smoke` (`tests/smoke/`: real services on ephemeral ports) |
| manual_approval | recorded as SKIPPED by the runner; enforced by the pipeline approval gate |

## Deployment adapters

`scripts/deploy.py --adapter local|artifact|iis` (or `DEPLOY_ADAPTER`) chooses how a version is
activated; retries, exit codes, history and the gate are identical for all three.

```bash
# Versioned artifact directories with an atomic "current" pointer
export ARTIFACT_ROOT=artifacts DEPLOY_ADAPTER=artifact
python scripts/deploy.py package --version v2
ARTIFACT_ROOT=artifacts uvicorn sample_app.main:app --port 9000   # serves artifacts/current
python scripts/deploy.py deploy --version v2 --url http://127.0.0.1:9000
```

IIS staging (Windows): `IIS_SITE_NAME`, `IIS_APP_POOL`, `IIS_RELEASES_ROOT`, `IIS_STATE_FILE`;
see `docs/IIS_STAGING.md`.

## Instrumentation and fault injection

- Every validation row stores `duration_ms`, `mode` (`risk-based` or `conventional`) and the
  runner's `run_id`. `python scripts/validate.py --change-id 1 --mode conventional` runs all
  six checks (Experiment A baseline).
- Test-only defect injection: `INJECT_FAILURE=integration_tests python scripts/validate.py ...`
  makes that check fail after running; evidence is marked `[TEST-ONLY INJECTED FAILURE]`.
- Sample-app faults: `FAULT_MODE=bad-health|bad-version|slow|crash`, or deploy a version named
  `v2-fault-crash` (any mode). `FAULT_SLOW_SECONDS` sets the `slow` delay (default 6 s).
- Reports: `GET /api/reports/summary` (with per-tier validation averages),
  `GET /api/reports/experiments?run_label=...`, raw rows at `GET /api/experiment-runs`.

## Script exit codes

| Script | Codes |
|---|---|
| `validate.py` | 0 all passed, 1 a check failed (later checks recorded SKIPPED), 2 usage or API error |
| `deploy.py deploy` | 0 deployed and verified, 1 verification failed and rollback succeeded, 2 rollback also failed, 3 refused by the gate, 4 not applied by the adapter |
| `deploy.py rollback` | 0 restored and verified, 2 failed |
| `deploy.py verify` | 0 healthy with the expected version, 1 not |
| `fwctl.py gate` | 0 gate open, 3 closed |

## Environment variables

| Variable | Default | Used by |
|---|---|---|
| `DB_PATH` | `data/framework.db` | API, `manage_keys.py` |
| `AUTH_ENABLED` | `true` | API (`false` = development profile) |
| `RATE_LIMIT_PER_MINUTE` | `120` | API, write endpoints per key |
| `FRAMEWORK_API_KEY` | unset | scripts (sent as `X-API-Key`) |
| `FRAMEWORK_URL` | `http://127.0.0.1:8000` | scripts |
| `SAMPLE_APP_URL` | `http://127.0.0.1:9000` | `deploy.py`, `demo_flow.py` |
| `VERSION_FILE` | `data/current_version.txt` | sample app, `deploy.py` |
| `BACKUP_FILE` | `data/previous_version.txt` | `deploy.py` |
| `VERSION_HISTORY_FILE` | `data/version_history.txt` | `deploy.py` |
| `VERSION_HISTORY_LIMIT` | `100` | `deploy.py` |
| `VERIFY_RETRIES` / `VERIFY_BACKOFF` / `VERIFY_TIMEOUT` | `3` / `0.5` / `5` | `deploy.py` |
| `VALIDATION_PYTHON` | project venv | `validate.py` |
| `VALIDATION_TIMEOUT` | `900` | `validate.py` |
| `INJECT_FAILURE` | unset | `validate.py` (test-only) |
| `FAULT_MODE` / `FAULT_SLOW_SECONDS` | unset / `6` | sample app |
| `JOBS_ENABLED` | `false` | API: allow the console to run validate.py / deploy.py |
| `JOBS_API_URL` | the API's own address | API: URL the job scripts call back |
| `JOB_TIMEOUT` | `900` | API: seconds before a job is stopped |
| `CORS_ORIGINS` | unset | API: comma-separated origins for a separately hosted console |

See `.env.example`.

## Development

```bash
make lint      # ruff check + format check + mypy + generated-docs check
make format    # apply formatting
make test
make coverage  # pytest with coverage, fails under 85%
make docs      # regenerate docs/API.md and docs/DATABASE.md
```

CI: `.github/workflows/ci.yml` (Python 3.9, 3.11, 3.12). The Jenkinsfile remains the
project's CI/CD pipeline. See `CONTRIBUTING.md` for the phase/branch workflow.

### Docker (not built on the development machine)

```bash
docker compose up --build    # framework :8000 (dev profile), sample app :9000, one-shot demo
```

## Troubleshooting

- **`NotOpenSSLWarning` from urllib3** on macOS system Python: harmless (LibreSSL); the
  scripts suppress it.
- **Port already in use**: stop the other uvicorn process or pick another port and pass
  `--api-url` / `--url`.
- **`deploy.py` reports a version mismatch**: the sample app and `deploy.py` must use the same
  `VERSION_FILE`; start both from the repository root.
- **Validation `dependency_validation` fails on unrelated packages**: the runner uses the
  project venv; set `VALIDATION_PYTHON` if your venv lives elsewhere.

## Documentation

`docs/AUDIT.md` (baseline audit), `docs/DECISIONS.md` (design decisions), `docs/prs/`
(per-phase change descriptions).

## Railway storage

Mount one persistent volume at `/data` on the production `bits-api` service.
Set `RAILWAY_RUN_UID=0` for mount setup and `BITS_REQUIRE_VOLUME=1` to prevent startup
without the mount. The launcher prepares `/data/bits` and switches to UID 10001 before
starting either server. Keep a single replica. SQLite, the current and previous target
versions, and version history share the volume. Keep the same volume attached when
redeploying. Back up the volume separately before replacing or deleting it.

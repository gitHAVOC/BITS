# Phase 0 Audit: v1.1 baseline

Date: 2026-12-21. Auditor: Claude Code (lead engineer role per `CLAUDE_CODE_PROMPT.md`).

## 1. What was in the folder

| Item | Notes |
|---|---|
| `BITS_Pilani_MTech_Project_Implementation_Final_v1.1.docx` | The specification (Parts A to F). Copied to `docs/BITS_Pilani_MTech_Project_Implementation_Final_v1_1.docx`. |
| `CLAUDE.md`, `CLAUDE_CODE_PROMPT.md` | Standing rules and phased work plan. |
| Anything else | Nothing. The folder was **not** a git repository and contained **no code**, no CI config. |

Actions taken:

- `git init -b main`, one empty root commit on `main`, then branch `phase-0-baseline`.
- The Part B source was extracted from the docx XML (stdlib `zipfile` + `ElementTree`, since `pandoc` is not installed) and written **byte-for-byte as specified**: `requirements.txt`, `pytest.ini`, `.gitignore`, `app/main.py`, `sample_app/main.py`, `scripts/validate.py`, `scripts/deploy.py`, `tests/test_framework.py`, `Jenkinsfile`, plus empty `__init__.py` files.
- Box-drawing check: the `│` characters in the extracted text occur only in the Part A directory tree. The code itself already contains ASCII `|` (`str | None` in `deploy.py`, `|| true` in the Jenkinsfile). No normalisation was required. All extracted code is pure ASCII.

## 2. Environment

| Item | Value |
|---|---|
| OS | macOS (Darwin 27.3) |
| Python | **3.9.6** (system `/usr/bin/python3`). No 3.11+ interpreter, Homebrew, uv or pyenv available. The owner chose to proceed on 3.9 (see `docs/DECISIONS.md` D-001). |
| SQLite | 3.54.0 |
| Installed (`pip freeze`) | fastapi 0.128.8, starlette 0.49.3, pydantic 2.13.5, uvicorn 0.39.0, pytest 8.4.2, httpx 0.28.1, requests 2.32.5 |
| git | 2.54.0; **no `gh` CLI and no remote**, so "PRs" are recorded as branch + `docs/prs/phase-N.md` description (D-002). |

## 3. Test baseline

```
$ .venv/bin/python -m pytest -v
collected 12 items
... (all PASSED)
============================== 12 passed in 0.34s ==============================
```

**12 tests, 12 passed.** The document says 13.

## 4. Endpoint exercise (Part C steps 7 to 12, every Part D endpoint)

Both services were started from the repo root (`uvicorn app.main:app --port 8000`, `uvicorn sample_app.main:app --port 9000`). Abridged transcript (full output kept during the audit run):

```
$ curl -sS -X POST /api/changes -d '{... "impact":20,"complexity":20,"criticality":20,"history":20}'
{"change_id":1,"risk_score":20.0,"risk_level":"LOW",...}
$ curl -sS -X POST /api/changes -d '{... "impact":60,"complexity":50,"criticality":50,"history":40}'
{"change_id":2,"risk_score":52.0,"risk_level":"MEDIUM",...}          <- doc says 51.5
$ curl -sS -X POST /api/changes -d '{... "impact":95,"complexity":90,"criticality":95,"history":90}'
{"change_id":3,"risk_score":93.0,"risk_level":"HIGH",...}            <- doc says 92.0
$ curl -sS -X POST /api/changes -d '{... "impact":92,"complexity":56,"criticality":79,"history":27}'
{"change_id":4,"risk_score":70.0,"risk_level":"MEDIUM",...}          <- shows 70.0 yet MEDIUM
$ curl -sS -X POST /api/changes/1/reassess -d '{"impact":80}'
{"change_id":1,"risk_score":41.0,"risk_level":"MEDIUM",...}
$ curl -sS -X POST /api/changes/1/validation-runs -d '{"check_name":"whatever","status":"passed"}'
{"recorded":true,"status":"PASSED"}                                   <- unknown check name accepted
$ curl -sS -X POST /api/changes/1/validation-runs -d '{"check_name":"unit_tests","status":"BOGUS"}'
{"detail":"Invalid validation status"}                                (HTTP 400)
$ curl -sS -X POST /api/changes/1/pipeline-runs -d '{"build_status":"anything-goes"}'
{"pipeline_run_id":1}                                                 <- free-form status accepted
$ curl -sS /api/reports/summary
{"total_changes":4,"risk_distribution":{"HIGH":1,"MEDIUM":3},...}
$ curl -sS /api/reports/export
ID,Title,Risk Score,Risk Level,Created At
1,Update application header,41.0,MEDIUM,...
$ curl -sS http://127.0.0.1:9000/health
{"status":"UP","version":"v1"}
$ python scripts/validate.py --change-id 2
Risk level: MEDIUM
unit_tests: PASSED / configuration_validation: PASSED / dependency_validation: PASSED / integration_tests: PASSED
$ python scripts/deploy.py deploy --version v2 --url http://127.0.0.1:9000
  File "scripts/deploy.py", line 35, in <module>
    def rollback(url: str | None = None) -> None:
TypeError: unsupported operand type(s) for |: 'type' and 'NoneType'
```

All other endpoints (`GET /api/health`, `GET /api/changes`, `GET /api/changes/{id}`, `GET .../policy`, `GET .../validation-runs`, `GET .../pipeline-runs`, `GET .../audit`) returned 200 with the expected shapes.

`deploy.py` cannot even be imported on Python 3.9 (PEP 604 syntax in a runtime-evaluated annotation). With a one-line `from __future__ import annotations` shim (scratch copy, not committed) it behaves as designed:

```
$ deploy --version v2       -> Verification successful: {'status': 'UP', 'version': 'v2'}  [exit 0]
$ rollback                  -> Restored previous version: v1 ... [exit 0]
$ rollback (again)          -> Restored previous version: v1     (single backup slot, no history)
$ deploy --version v3 --url http://127.0.0.1:9999
requests.exceptions.ConnectionError: ... Connection refused         (raw traceback, exit 1)
```

## 5. Known issues from `CLAUDE.md`: confirmed or refuted

| # | Claim | Verdict | Evidence |
|---|---|---|---|
| 1 | Sample MEDIUM/HIGH scores are 52.0/93.0, not 51.5/92.0 | **Confirmed** | API returned `52.0` and `93.0` (section 4). Hand check: 60·.35+50·.25+50·.25+40·.15 = 21+12.5+12.5+6 = 52.0; 95·.35+90·.25+95·.25+90·.15 = 33.25+22.5+23.75+13.5 = 93.0. |
| 2 | Suite has 12 tests, not 13 | **Confirmed** | `collected 12 items ... 12 passed`. |
| 3 | Float boundary misclassification | **Confirmed** | `calculate_risk(92,56,79,27)` -> `(70.0, 'MEDIUM')`, raw float `69.99999999999999`. `calculate_risk(51,15,55,31)` -> `(40.0, 'LOW')`, raw `39.99999999999999`. Over 3,000,000 seeded random vectors (seed 0): **205 misclassified** (prompt said "about 212"; same order of magnitude, different RNG). Worse, the displayed score (rounded) says 70.0 while the tier says MEDIUM. |
| 4 | `expanded_smoke_tests` runs the entire suite | **Confirmed** | `validate.py` maps it to `pytest tests -q` (no filter): all 12 tests, a strict superset of `unit_tests` (`-k "risk or policy"`, 7 tests) and `integration_tests` (`-k api`, 5 tests). |
| 5 | Summary claims a Stage 2 lint/pre-check that does not exist | **Confirmed** | Jenkinsfile stages: Install Dependencies, Retrieve Risk Policy, Risk-Based Validation, Manual Approval, Deployment, Post-Deployment Verification. No lint/pre-check stage. |
| 6 | Policy is advisory only | **Confirmed** | `deploy.py` takes no change id and never queries validations or approval. Jenkins "Manual Approval" records no approver. Nothing blocks a deploy after a FAILED check. |
| 7 | Audit trail is not immutable | **Confirmed** | `sqlite3 data/framework.db "UPDATE audit SET event='TAMPERED' WHERE id=1; DELETE FROM audit WHERE id=2;"` succeeded; row 1 now reads `TAMPERED`, row 2 is gone. |
| 8 | `│` vs `|` in extracted text | **Refuted for this docx** | Only the Part A tree contains `│`. Code already has ASCII `|`. |

## 6. Additional findings (not in `CLAUDE.md`)

1. `deploy.py` crashes on import under Python < 3.10 (`str | None`). Fixed in Phase 1 with `from __future__ import annotations`.
2. Scripts print raw tracebacks for expected failures (deploy to an unreachable URL; validate on a failed check raises `RuntimeError` with the full evidence).
3. `check_name` and all pipeline statuses are free-form strings (`"whatever"`, `"anything-goes"` accepted).
4. Reassess always writes `RISK_REASSESSED` even when nothing changed, and does not record the previous score/tier.
5. `rollback` with only one backup slot: a second rollback "restores" the same version again; there is no history.
6. Tests use a module-level `tempfile` hack that runs at import time, shares one DB across all tests (test order matters) and never deletes the file. The `TestClient` is not used as a context manager, so the lifespan never runs in tests.
7. `.gitignore` does not ignore `.venv/`.
8. On macOS system Python, `requests`/`urllib3` v2 emits a `NotOpenSSLWarning` (LibreSSL). Harmless; suppressed in scripts from Phase 1.
9. The Jenkinsfile `environment {}` block declares `RISK_LEVEL = ''` etc.; values set in `environment {}` are not reliably overridable through `env.X =` in declarative pipelines. Phase 1 moves mutable state to script variables.
10. `validate.py`'s `pip check` runs in whatever interpreter launched the script; on a polluted global interpreter it would fail for unrelated packages.

## 7. Phase 1 plan (summary)

Files: `app/` (split into `config.py`, `db.py`, `risk.py`, `models.py`, `main.py`), `scripts/validate.py`, `scripts/deploy.py`, `Jenkinsfile`, `tests/conftest.py` + new test modules, `pyproject.toml`, `Makefile`, `.env.example`, `.gitignore`, `README.md`, `docs/DECISIONS.md`.

Tests to add: integer-exact tier boundaries + 300k seeded property test, corrected sample scores, per-test temp DB fixture, reassess/404/422/400, FK enforcement, history ordering, CSV content, summary aggregation, audit triggers, migrations upgrade-in-place, typed vocabularies, script exit codes.

Risks: response-shape compatibility (kept: `risk_score` stays a float), Python 3.9 compatibility (use `Optional[...]` in Pydantic models, `from __future__ import annotations` elsewhere), and Jenkinsfile cannot be executed here (no Jenkins/Docker), so it gets a careful manual review.

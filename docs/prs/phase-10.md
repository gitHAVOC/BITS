# PR: phase-10-console

## What changed
- **Frontend** `frontend/` (React 18, TypeScript, Vite; Vitest + Testing Library): a test console for the framework.
  - Connection: backend, auth, jobs and target status; in-memory keyring (keys validated with `/api/whoami`, role shown, active key selectable, approver key used for approvals).
  - Changes: list with tier filter and gate status; Register: sliders and presets (including the 40.00 and 70.00 boundaries) with a live preview from the backend engine, a threshold meter, contributions and the required checks.
  - Change workspace: overview and reassess (with invalidation feedback), validation jobs (risk-based or conventional, test-only defect injection) with live output and a results table plus manual recording, approvals (approver = key), gate with per-check view, deploy / verify / rollback jobs with fault selection, adapter and admin-only forced override, pipeline-run recording and history, audit trail.
  - Scenarios: six end-to-end checks of the framework's claims, run one by one or all together.
  - Target & jobs: live target health, version history, recent jobs with output.
- **Backend additions** (additive): `GET /api/config` (public), `GET /api/whoami`, `GET /api/risk/preview` (public), `GET /api/target`, `POST /api/jobs`, `GET /api/jobs`, `GET /api/jobs/{id}` (`app/jobs.py`, off unless `JOBS_ENABLED=true`, D-042), optional CORS (`CORS_ORIGINS`), built console served at `/console`. `JOB_SUBMITTED` audit events.
- `scripts/dev_stack.py` (API with jobs on + sample app), Makefile `console-*` targets, CI job for the frontend (typecheck, tests, build), README section.

## Found and fixed while testing it live
- The test suite was not hermetic against a parent process's server settings: running it *inside* a console job inherited `JOBS_ENABLED=true` and two tests failed. `tests/conftest.py` now clears every server setting; the suite passes even with hostile values set (`JOBS_ENABLED=true SAMPLE_APP_URL=... VERIFY_RETRIES=9 pytest`).
- The live job also caught that `docs/API.md` was stale after adding endpoints (the docs-drift unit test failed); regenerated.
- The Connection page validated keys with the global `fetch` instead of the app's client (caught by a component test).
- Contribution bars rendered 58 px wide; fixed.

## How it was tested
- Backend: `pytest` **326 passed, 1 skipped** (Phase 9: 303). New integration tests for config, whoami, preview, target status, jobs (disabled by default, submit, command construction, fault and force, 10 invalid requests, 404s, role checks, runs as the caller); a smoke test that runs real validate and deploy jobs through a live API and sample app.
- Frontend: `tsc --noEmit` clean; **12 Vitest tests** (client headers and errors, job polling, scenario runner incl. a float-style misclassification and the rollback flow, key prompt with auth on, live preview, change list); production build 192 kB JS (59 kB gzip).
- Live, with auth on: added admin and approver keys, ran all six scenarios against the real stack; all passed (after the isolation fix above). Checked the workspace, the register page, desktop and 375 px, light and dark.

Tests: backend before 303 (+1 skipped), after 326 (+1 skipped); frontend 12.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

## Follow-up: dependency audit
`npm ci` reported 6 advisories (3 critical, 3 moderate), all in development tooling (Vite dev server / esbuild, Vitest, `@vitest/mocker`, `tinypool`); none were in the shipped bundle, which contains only React. Upgraded to Vite 8, Vitest 5, `@vitejs/plugin-react` 6 and jsdom 31: `npm audit` now reports 0 vulnerabilities, the 12 frontend tests pass, and the build is 189 kB (58 kB gzip). Vite 8 needs Node 20.19+ or 22.12+ (declared in `engines`; CI uses Node 22).

## Follow-up: hosting on GitHub Pages
- Frontend: configurable backend URL (Connection page; default from `VITE_API_BASE`), clear message and start command when the backend is unreachable, links to `/docs` and `/dashboard` follow the backend URL; `npm run build:pages` (`base=/BITS/`).
- Backend: `Access-Control-Allow-Private-Network` on preflights from allowed origins; `scripts/dev_stack.py` allows `https://githavoc.github.io` and the Vite dev server by default (`CORS_ORIGINS` overrides).
- `.github/workflows/pages.yml` publishes `frontend/` to the `gh-pages` branch (D-044).
- Tests: frontend 13 (new: base URL prefix and network-failure message); backend smoke test for CORS and the private-network preflight, including a disallowed origin.

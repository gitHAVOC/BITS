# PR: phase-7-adapters

## What changed
- `scripts/adapters/`: `DeploymentAdapter` protocol (`current_version`, `deploy`, `verify`, `rollback`), shared `HttpVerifier`, `CommandRunner`/`SubprocessRunner` (no shell), `validate_version`.
  - `LocalVersionFileAdapter`: the v1.1 version-file behaviour, now behind the interface (default).
  - `ArtifactDirectoryAdapter`: `artifacts/<version>/VERSION`, atomic `current` symlink, junction then copy fallback on Windows, `.previous` marker; `deploy.py package --version vN`. The sample app serves `ARTIFACT_ROOT/current/VERSION`.
  - `IISStagingAdapter`: re-points the IIS staging site's physical path via `WebAdministration`, recycles the app pool, remembers the previous path; all PowerShell through `CommandRunner`.
- `scripts/deploy.py` refactored onto adapters; `--adapter local|artifact|iis` or `DEPLOY_ADAPTER`; same retries, exit codes, history and gate for every adapter; new exit code 4 (not applied, D-034). Existing function signatures are kept (the harness and tests use them).
- Jenkins: `DEPLOY_ADAPTER` choice parameter passed to deploy/verify/rollback; exit 4 handled.
- `docs/IIS_STAGING.md`: manual verification on a Windows host. `@pytest.mark.iis` tests are skipped unless `RUN_IIS_TESTS=1`.

## How it was tested
- `pytest`: **301 passed, 1 skipped** (Phase 6: 273). Contract tests run against `local` and `artifact` (deploy switches, rollback restores, verify, invalid names, shared exit codes and history); artifact specifics (missing release = exit 4 with nothing switched, symlink, releases survive, duplicate package, Windows junction then copy fallback, sample app reads `ARTIFACT_ROOT`); adapter selection; IIS with a fake runner (exact commands and quoting, pool recycle, rollback, missing release, permission error, shared exit codes with fault rollback, unsafe names, literal escaping).
- Smoke: `deploy.py package` then deploy v1, v2 and a faulty v3 through the artifact adapter against a live sample app: exit 1, `current` back on v2.
- **Not verified:** a real IIS round trip (no Windows host); the procedure is in `docs/IIS_STAGING.md` (D-037).

Tests: before 273, after 301 (+1 skipped).

🤖 Generated with [Claude Code](https://claude.com/claude-code)

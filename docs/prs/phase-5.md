# PR: phase-5-security

## What changed
- Migration 6: `api_keys` (key_id, name, role, salt, key_hash, created_at, revoked_at), `audit.actor`, `approvals.key_id`, `approvals.on_behalf_of`.
- `app/auth.py`: `X-API-Key` authentication, salted SHA-256 hashes (D-027), roles `submitter`, `approver`, `admin` enforced by FastAPI dependencies; reads need any role; `/`, `/api/health`, docs stay public. `AUTH_ENABLED` (default true; false = development profile).
- Approver identity from the principal; `key_id` stored; a body name is kept as `on_behalf_of` (D-028). Gate-override actor from the principal.
- Every audit event records `actor` (D-030).
- `app/ratelimit.py`: per-key token bucket on every write endpoint, `RATE_LIMIT_PER_MINUTE` (default 120), HTTP 429 + `Retry-After`.
- Input hardening: description 5000, evidence 20000, pipeline details 2000, approver/actor 100 characters; CSV export prefixes cells starting with `=`, `+`, `-`, `@`, tab or CR with a single quote.
- `scripts/manage_keys.py create|list|revoke`. Scripts send `FRAMEWORK_API_KEY`. Jenkins reads a submitter key from credential `bits-framework-submitter-key` and approves with `bits-framework-approver-key`. The benchmark harness runs its framework with auth on, with its own submitter key and a `benchmark-bot` approver key. `make run-api-dev`.

## Backward compatibility (flagged)
**Breaking by design:** with the default `AUTH_ENABLED=true`, every non-health endpoint now needs `X-API-Key`. The v1.1 behaviour is available as the development profile (`AUTH_ENABLED=false`), in which all paths and shapes are unchanged. `ApprovalRequest.approver` and `GateOverrideRequest.actor` became optional (ignored when auth is on). New response fields (`key_id`, `on_behalf_of`, `actor`) are additive.

## How it was tested
- `pytest`: **259 passed** (Phase 4: 226). New: 401 (missing, malformed, wrong secret, revoked), public health, role matrices for submitter/approver/admin (403 and happy paths), approver identity from the key with `on_behalf_of`, audit actor per event, dev-profile actor, hashes only in storage, secure default parsing, rate limit 429 with Retry-After and separate buckets, length limits, CSV formula injection, `manage_keys` CLI.
- Smoke: a real framework process with auth on; `validate.py --dry-run` and `fwctl.py` authenticate with keys, a bad key gets a one-line 401 error, an approval through an approver key records `on_behalf_of`.

Tests: before 226, after 259.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

# PR: phase-2-gate

## What changed
- Migration 4: `approvals` table (id, change_id FK, approver, decision APPROVED/REJECTED with a CHECK constraint, justification, invalidated_at, created_at) and `validations.invalidated_at`.
- `POST /api/changes/{id}/approvals` (justification required for REJECTED, 422 otherwise) and `GET /api/changes/{id}/approvals`. Each decision writes `APPROVAL_APPROVED` / `APPROVAL_REJECTED` to the audit trail.
- `GET /api/changes/{id}/gate` returning `{change_id, allowed, risk_level, required, passed, failed, missing, approval_required, approval, reasons}` (`app/gate.py`).
- Reassess: raising the tier invalidates results for the checks the new tier adds (and approvals when entering HIGH); `RISK_REASSESSED` records old and new score and tier. The response gains `previous_risk_level` and `invalidated_checks` (additive).
- `POST /api/changes/{id}/gate-overrides` writes `GATE_OVERRIDDEN` with actor, reason and the gate's reasons.
- `scripts/deploy.py deploy --change-id N` refuses with exit 3 when the gate is closed or cannot be evaluated; `--force --reason` records the override first. `scripts/fwctl.py gate|approve` subcommands.
- Jenkinsfile: Manual Approval collects DECISION + JUSTIFICATION with `submitterParameter: 'APPROVER'` and records it through the approvals endpoint (free text via `withEnv`); new Gate Check stage; Deployment passes `--change-id` and maps exit 3 to `BLOCKED`.

## Backward compatibility
All new endpoints and fields are additive. `RISK_REASSESSED` audit `details` changed from `Score=..; Level=..` text to JSON (D-012). `deploy.py` without `--change-id` behaves as before, with a note that the gate was not checked (D-013).

## How it was tested
- `pytest`: **173 passed** (Phase 1: 138). New: gate matrices for LOW/MEDIUM/HIGH (all pass, nothing recorded, one failed, SKIPPED counts as missing), HIGH needs approval, rejected approval, latest result wins, stale results after tier increase, approval invalidation on re-entering HIGH, same-tier reassess keeps results, reassess audit content, override audit, override reason length, deploy exit 3, force with reason, force without reason, gate fails closed, fwctl gate/approve, free text through env.
- Smoke test `test_gate_blocks_then_allows_real_deploy`: real framework and sample app processes; `deploy.py --change-id` exits 3 and leaves v1, then after passing checks and an approval deploys v3.
- Jenkinsfile: not executed (no Jenkins here); reviewed manually.

Tests: before 138, after 173.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

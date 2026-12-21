# PR: phase-0-baseline

## What changed
- Initialised the repository and added the v1.1 source exactly as specified in Part B of the implementation document (extracted from the docx XML, no edits).
- Added `docs/AUDIT.md` (environment, test baseline, endpoint exercise, confirmation of every known issue with evidence) and `docs/DECISIONS.md`.

## Why
Establish a faithful baseline before any change, so every later fix has a before/after.

## How it was tested
- `pytest -v`: 12 collected, 12 passed (document claims 13).
- Every Part D endpoint exercised with curl against live services; `validate.py` run for a MEDIUM change; `deploy.py` fails to import on Python 3.9 (recorded as a finding).

## Deferred
All fixes go to Phase 1.

Tests: before 0 (no repo), after 12.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

# PR: phase-6-dashboard

## What changed
- `/dashboard` (static, served by the framework; `app/static/dashboard/`): vanilla HTML, CSS and JS, no build step, no third-party code.
  - **Change queue:** id, title, tier badge, score, latest gate status (icon + label), created time; tier filter, sort, paging.
  - **Change detail:** gate decision with reasons, factor contribution bars (weight x value), required checks with latest result, duration, mode and expandable evidence, approvals (approver, on behalf of, justification, invalidated), pipeline run timeline, audit trail with actor.
  - **Overview:** totals, validation pass rate, rollback count, experiment runs; risk distribution, validation results, deployment verification, average validation time per experiment and per tier.
  - Auto-refresh every 10 s with a visible "Updated" time; focus is preserved across refreshes; key prompt on 401, key kept in memory only; light and dark (system or toggle); semantic landmarks, skip link, captions, scoped headers, keyboard-reachable controls, focus rings, reduced-motion and forced-colours handling; works at 375 px.
- API (additive): `GET /api/changes?risk_level=&page=&page_size=&sort=&order=` (paging opt-in, D-031), `GET /api/changes/{id}/breakdown`, `rollback_results` in `/api/reports/summary`, `dashboard` link in `GET /`.

## How it was tested
- `pytest`: **273 passed** (Phase 5: 259). New: list unchanged without params, filter keeps list shape, envelope and paging, filter + sort, parameter validation (page 0, page_size 101, unknown tier, sort injection attempt, bad order), breakdown values and 404, rollback counts, root link; smoke: dashboard served over real HTTP with `<main id="app">` and its assets, and with auth on the page is public while data returns 401.
- Manual check in a browser against a seeded database with auth on: key prompt, queue, a change with a failed check (gate closed with reasons), overview; dark and light; 375 px width. Found and fixed: the `hidden` key form stayed visible (CSS `display` overrode `[hidden]`), chart text too small when the SVG scaled down, a clipped experiment label, and the Gate column pushed off-screen on phones.

Tests: before 259, after 273.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

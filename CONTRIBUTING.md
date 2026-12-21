# Contributing

## Workflow: one branch per phase

The work is organised in phases (see `CLAUDE_CODE_PROMPT.md`). Each phase:

1. Branch from the previous phase: `git checkout -b phase-N-short-name`. Never commit to
   `main` directly; never force-push or rewrite shared history.
2. Write a short plan (files, tests, risks). For a bug, write the failing test first, then
   the fix.
3. Make small, atomic commits with imperative messages, for example
   `Fix tier classification at float boundaries`.
4. Before every commit: `make lint`, `mypy app scripts`, `make test`. Do not claim something
   works without running it.
5. Record design choices and discrepancies in `docs/DECISIONS.md`; regenerate
   `docs/API.md` and `docs/DATABASE.md` with `python scripts/gen_docs.py` if the API or schema
   changed (CI fails otherwise).
6. Open one PR per phase. The description (kept in `docs/prs/phase-N.md`) states what changed,
   why, how it was tested, test counts before and after, backward-compatibility notes and
   anything deferred.

## Rules that are easy to break

* Classify risk only with integer arithmetic (`app/risk.py`).
* Never UPDATE or DELETE `audit` rows; write the audit event in the same transaction as the
  change it describes.
* Schema changes only as a new migration appended to `MIGRATIONS` in `app/db.py`.
* Tests never touch `data/framework.db` (the `isolated_env` fixture handles it).
* Keep endpoint paths and response shapes backward compatible, or flag the break in the PR.
* No secrets in the repository; configuration comes from environment variables.
* Benchmark numbers in docs must come from a committed `results/` run, with its seed and
  command.

## Local setup

```bash
make install
make test
make lint
.venv/bin/mypy app scripts
```

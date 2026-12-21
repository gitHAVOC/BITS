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

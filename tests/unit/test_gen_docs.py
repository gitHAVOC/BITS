"""docs/API.md and docs/DATABASE.md must match the code (regenerate with gen_docs.py)."""

from __future__ import annotations

from scripts import gen_docs


def test_generated_docs_are_current() -> None:
    assert gen_docs.main(["--check"]) == 0, "run: python scripts/gen_docs.py"


def test_every_route_has_a_role_entry() -> None:
    roles = gen_docs._roles()
    assert roles[("post", "/api/changes/{change_id}/approvals")] == "approver"
    assert roles[("post", "/api/changes/{change_id}/gate-overrides")] == "admin"
    assert roles[("get", "/api/health")] == "public"

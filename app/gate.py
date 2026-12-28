"""Deployment gate: turns the advisory policy into an enforceable decision.

Rule: every required check except ``manual_approval`` must have its latest *valid* result
equal to PASSED, and for HIGH changes the latest valid approval must be APPROVED.

* latest FAILED                    -> ``failed``
* no result, or latest SKIPPED     -> ``missing`` (the check did not actually run)
* results invalidated by a tier increase are ignored (``invalidated_at`` is set)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.db import reader
from app.settings import for_change

APPROVAL_CHECK = "manual_approval"


def latest_results(change_id: int) -> Dict[str, Dict[str, Any]]:
    with reader() as db:
        rows = db.execute(
            """
            SELECT v.* FROM validations v
            JOIN (SELECT check_name, MAX(id) AS id FROM validations
                  WHERE change_id = ? AND invalidated_at IS NULL GROUP BY check_name) latest
              ON latest.id = v.id
            """,
            (change_id,),
        ).fetchall()
    return {row["check_name"]: dict(row) for row in rows}


def latest_approval(change_id: int) -> Optional[Dict[str, Any]]:
    with reader() as db:
        row = db.execute(
            "SELECT * FROM approvals WHERE change_id = ? AND invalidated_at IS NULL "
            "ORDER BY id DESC LIMIT 1",
            (change_id,),
        ).fetchone()
    return dict(row) if row else None


def evaluate(change: Dict[str, Any]) -> Dict[str, Any]:
    level = change["risk_level"]
    required = for_change(change)["required_checks"]
    results = latest_results(change["id"])
    passed: List[str] = []
    failed: List[str] = []
    missing: List[str] = []
    for check in required:
        if check == APPROVAL_CHECK:
            continue
        status = results.get(check, {}).get("status")
        if status == "PASSED":
            passed.append(check)
        elif status == "FAILED":
            failed.append(check)
        else:
            missing.append(check)

    approval = latest_approval(change["id"])
    approval_required = level == "HIGH"
    reasons = [f"check {c} failed" for c in failed]
    reasons += [f"check {c} has no PASSED result" for c in missing]
    if approval_required:
        if approval is None:
            reasons.append("HIGH risk change has no approval")
        elif approval["decision"] != "APPROVED":
            reasons.append(f"latest approval is {approval['decision']}")
    return {
        "change_id": change["id"],
        "allowed": not reasons,
        "risk_level": level,
        "required": required,
        "passed": passed,
        "failed": failed,
        "missing": missing,
        "approval_required": approval_required,
        "approval": approval,
        "reasons": reasons,
    }

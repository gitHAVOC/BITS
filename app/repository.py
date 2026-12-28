"""Database helper functions. Route handlers call these instead of writing SQL inline."""

from __future__ import annotations

import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from app.db import audit_event, now, reader, transaction


class NotFound(Exception):
    pass


def _rows(rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(row) for row in rows]


# --- Changes ---------------------------------------------------------------


def insert_change(
    title: str,
    description: str,
    factors: Dict[str, int],
    score: float,
    level: str,
    metadata: Optional[dict] = None,
) -> int:
    with transaction() as db:
        cursor = db.execute(
            """
            INSERT INTO changes (title, description, impact, complexity, criticality, history,
                                 risk_score, risk_level, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                title,
                description,
                factors["impact"],
                factors["complexity"],
                factors["criticality"],
                factors["history"],
                score,
                level,
                now(),
            ),
        )
        change_id = int(cursor.lastrowid or 0)
        if metadata:
            db.execute(
                "UPDATE changes SET change_type=?, environment=?, "
                "component=?, policy_json=? WHERE id=?",
                (
                    metadata["change_type"],
                    metadata["environment"],
                    metadata["component"],
                    metadata["policy_json"],
                    change_id,
                ),
            )
        audit_event(db, change_id, "CHANGE_CREATED", f"Score={score}; Level={level}")
    return change_id


def get_change(change_id: int) -> Dict[str, Any]:
    with reader() as db:
        row = db.execute("SELECT * FROM changes WHERE id = ?", (change_id,)).fetchone()
    if not row:
        raise NotFound("Change not found")
    return dict(row)


SORTABLE = {
    "id": "id",
    "created_at": "created_at",
    "risk_score": "risk_score",
    "title": "title COLLATE NOCASE",
}


def list_changes(
    risk_level: Optional[str] = None,
    limit: Optional[int] = None,
    offset: int = 0,
    sort: str = "id",
    descending: bool = True,
) -> List[Dict[str, Any]]:
    query = "SELECT * FROM changes"
    params: List[Any] = []
    if risk_level:
        query += " WHERE risk_level = ?"
        params.append(risk_level)
    query += f" ORDER BY {SORTABLE[sort]} {'DESC' if descending else 'ASC'}, id DESC"
    if limit is not None:
        query += " LIMIT ? OFFSET ?"
        params += [limit, offset]
    with reader() as db:
        return _rows(db.execute(query, params).fetchall())


def count_changes(risk_level: Optional[str] = None) -> int:
    with reader() as db:
        if risk_level:
            row = db.execute(
                "SELECT COUNT(*) FROM changes WHERE risk_level = ?", (risk_level,)
            ).fetchone()
        else:
            row = db.execute("SELECT COUNT(*) FROM changes").fetchone()
    return int(row[0])


def update_change_risk(
    change_id: int,
    factors: Dict[str, int],
    score: float,
    level: str,
    audit_details: str,
    invalidate_checks: Sequence[str] = (),
) -> None:
    """Store a reassessment; invalidate results for checks a higher tier adds (same txn)."""
    with transaction() as db:
        db.execute(
            """
            UPDATE changes
            SET impact=?, complexity=?, criticality=?, history=?, risk_score=?, risk_level=?
            WHERE id=?
            """,
            (
                factors["impact"],
                factors["complexity"],
                factors["criticality"],
                factors["history"],
                score,
                level,
                change_id,
            ),
        )
        stamp = now()
        for check in invalidate_checks:
            db.execute(
                "UPDATE validations SET invalidated_at = ? "
                "WHERE change_id = ? AND check_name = ? AND invalidated_at IS NULL",
                (stamp, change_id, check),
            )
        if "manual_approval" in invalidate_checks:
            db.execute(
                "UPDATE approvals SET invalidated_at = ? "
                "WHERE change_id = ? AND invalidated_at IS NULL",
                (stamp, change_id),
            )
        audit_event(db, change_id, "RISK_REASSESSED", audit_details)


# --- Validations -----------------------------------------------------------


def insert_validation(
    change_id: int,
    check_name: str,
    status: str,
    evidence: Optional[str],
    duration_ms: Optional[int] = None,
    mode: Optional[str] = None,
    run_id: Optional[str] = None,
) -> int:
    with transaction() as db:
        cursor = db.execute(
            """
            INSERT INTO validations (change_id, check_name, status, evidence, created_at,
                                     duration_ms, mode, run_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (change_id, check_name, status, evidence, now(), duration_ms, mode, run_id),
        )
        suffix = f" ({mode})" if mode else ""
        audit_event(db, change_id, "VALIDATION_RECORDED", f"{check_name}: {status}{suffix}")
        return int(cursor.lastrowid or 0)


def list_validations(change_id: int) -> List[Dict[str, Any]]:
    with reader() as db:
        return _rows(
            db.execute(
                "SELECT * FROM validations WHERE change_id = ? ORDER BY id DESC", (change_id,)
            ).fetchall()
        )


# --- Pipeline runs ---------------------------------------------------------


def insert_pipeline_run(change_id: int, fields: Dict[str, Any]) -> int:
    with transaction() as db:
        cursor = db.execute(
            """
            INSERT INTO pipeline_runs (change_id, build_status, approval_status,
                                       deployment_status, verification_status,
                                       rollback_status, details, created_at, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                change_id,
                fields["build_status"],
                fields["approval_status"],
                fields["deployment_status"],
                fields["verification_status"],
                fields["rollback_status"],
                fields.get("details"),
                now(),
                fields.get("duration_ms"),
            ),
        )
        audit_event(db, change_id, "PIPELINE_RECORDED", json.dumps(fields))
        return int(cursor.lastrowid or 0)


def list_pipeline_runs(change_id: int) -> List[Dict[str, Any]]:
    with reader() as db:
        return _rows(
            db.execute(
                "SELECT * FROM pipeline_runs WHERE change_id = ? ORDER BY id DESC", (change_id,)
            ).fetchall()
        )


# --- Approvals and gate overrides ------------------------------------------


def insert_approval(
    change_id: int,
    approver: str,
    decision: str,
    justification: Optional[str],
    key_id: Optional[str] = None,
    on_behalf_of: Optional[str] = None,
) -> Dict[str, Any]:
    with transaction() as db:
        cursor = db.execute(
            "INSERT INTO approvals (change_id, approver, decision, justification, created_at, "
            "key_id, on_behalf_of) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (change_id, approver, decision, justification, now(), key_id, on_behalf_of),
        )
        approval_id = int(cursor.lastrowid or 0)
        audit_event(
            db,
            change_id,
            f"APPROVAL_{decision}",
            json.dumps(
                {
                    "approval_id": approval_id,
                    "approver": approver,
                    "key_id": key_id,
                    "on_behalf_of": on_behalf_of,
                    "justification": justification,
                }
            ),
        )
        row = db.execute("SELECT * FROM approvals WHERE id = ?", (approval_id,)).fetchone()
    return dict(row)


def list_approvals(change_id: int) -> List[Dict[str, Any]]:
    with reader() as db:
        return _rows(
            db.execute(
                "SELECT * FROM approvals WHERE change_id = ? ORDER BY id DESC", (change_id,)
            ).fetchall()
        )


def record_gate_override(change_id: int, actor: str, reason: str, gate: Dict[str, Any]) -> None:
    with transaction() as db:
        audit_event(
            db,
            change_id,
            "GATE_OVERRIDDEN",
            json.dumps({"actor": actor, "reason": reason, "gate_reasons": gate["reasons"]}),
        )


def record_job_submission(
    change_id: Optional[int], job_id: int, kind: str, params: Dict[str, Any]
) -> None:
    safe = {k: v for k, v in params.items() if v not in (None, [], False)}
    with transaction() as db:
        audit_event(
            db,
            change_id,
            "JOB_SUBMITTED",
            json.dumps({"job_id": job_id, "kind": kind, "params": safe}),
        )


# --- Audit and reports -----------------------------------------------------


def list_audit(change_id: int) -> List[Dict[str, Any]]:
    with reader() as db:
        return _rows(
            db.execute(
                "SELECT * FROM audit WHERE change_id = ? ORDER BY id ASC", (change_id,)
            ).fetchall()
        )


def summary_counts() -> Dict[str, Any]:
    with reader() as db:
        total = db.execute("SELECT COUNT(*) AS n FROM changes").fetchone()["n"]
        levels = db.execute(
            "SELECT risk_level, COUNT(*) AS count FROM changes GROUP BY risk_level"
        ).fetchall()
        validations = db.execute(
            "SELECT status, COUNT(*) AS count FROM validations GROUP BY status"
        ).fetchall()
        pipelines = db.execute(
            "SELECT verification_status, COUNT(*) AS count FROM pipeline_runs "
            "GROUP BY verification_status"
        ).fetchall()
    with reader() as db:
        rollbacks = db.execute(
            "SELECT rollback_status, COUNT(*) AS count FROM pipeline_runs "
            "WHERE rollback_status NOT IN ('NOT_REQUIRED') GROUP BY rollback_status"
        ).fetchall()
    return {
        "total_changes": total,
        "risk_distribution": {row["risk_level"]: row["count"] for row in levels},
        "validation_results": {row["status"]: row["count"] for row in validations},
        "deployment_verification": {row["verification_status"]: row["count"] for row in pipelines},
        "rollback_results": {row["rollback_status"]: row["count"] for row in rollbacks},
    }


def validation_runs_by_tier() -> List[Dict[str, Any]]:
    """One row per runner invocation (run_id): tier, total duration, checks executed."""
    with reader() as db:
        return _rows(
            db.execute(
                """
                SELECT c.risk_level AS risk_level, v.run_id AS run_id,
                       SUM(COALESCE(v.duration_ms, 0)) AS total_ms,
                       SUM(CASE WHEN v.status != 'SKIPPED' THEN 1 ELSE 0 END) AS executed
                FROM validations v JOIN changes c ON c.id = v.change_id
                WHERE v.run_id IS NOT NULL
                GROUP BY v.run_id
                """
            ).fetchall()
        )


EXPERIMENT_COLUMNS = (
    "experiment",
    "run_label",
    "change_id",
    "risk_level",
    "started_at",
    "finished_at",
    "checks_planned",
    "checks_executed",
    "validation_ms",
    "validation_outcome",
    "deploy_attempted",
    "deploy_succeeded",
    "verification_failed",
    "rollback_attempted",
    "rollback_succeeded",
    "injected_defect",
    "defect_detected",
    "injected_fault",
    "service_healthy_after",
    "deploy_ms",
    "notes",
)


def insert_experiment_run(fields: Dict[str, Any]) -> int:
    values = [fields.get(c) for c in EXPERIMENT_COLUMNS]
    with transaction() as db:
        cursor = db.execute(
            f"INSERT INTO experiment_runs ({', '.join(EXPERIMENT_COLUMNS)}, created_at) "
            f"VALUES ({', '.join('?' for _ in EXPERIMENT_COLUMNS)}, ?)",
            (*values, now()),
        )
        run_id = int(cursor.lastrowid or 0)
        audit_event(
            db,
            fields["change_id"],
            "EXPERIMENT_RUN_RECORDED",
            json.dumps(
                {
                    "experiment_run_id": run_id,
                    "experiment": fields["experiment"],
                    "run_label": fields["run_label"],
                }
            ),
        )
    return run_id


def list_experiment_runs(
    experiment: Optional[str] = None, run_label: Optional[str] = None
) -> List[Dict[str, Any]]:
    query = "SELECT * FROM experiment_runs WHERE 1=1"
    params: List[Any] = []
    if experiment:
        query += " AND experiment = ?"
        params.append(experiment)
    if run_label:
        query += " AND run_label = ?"
        params.append(run_label)
    with reader() as db:
        return _rows(db.execute(query + " ORDER BY id ASC", params).fetchall())


def all_changes_ascending() -> List[Dict[str, Any]]:
    with reader() as db:
        return _rows(db.execute("SELECT * FROM changes ORDER BY id ASC").fetchall())

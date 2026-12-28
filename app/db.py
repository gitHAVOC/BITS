"""SQLite access, schema migrations and integrity rules.

Every connection enables foreign keys. Schema changes are ordered, idempotent migrations
recorded in ``schema_version``; existing v1.1 databases upgrade in place. Later phases add
schema only by appending to ``MIGRATIONS``.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from typing import Callable, Iterator, List, Optional, Tuple

from app import config
from app.context import current_actor


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect(path: Optional[str] = None) -> sqlite3.Connection:
    target = path or config.db_path()
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    db = sqlite3.connect(target, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON;")
    db.execute("PRAGMA busy_timeout = 15000;")
    return db


@contextmanager
def transaction(path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    """One connection, one transaction: commit on success, roll back on error, always close."""
    with closing(connect(path)) as db, db:
        yield db


@contextmanager
def reader(path: Optional[str] = None) -> Iterator[sqlite3.Connection]:
    with closing(connect(path)) as db:
        yield db


def table_columns(db: sqlite3.Connection, table: str) -> List[str]:
    return [row["name"] for row in db.execute(f"PRAGMA table_info({table})").fetchall()]


def add_column(db: sqlite3.Connection, table: str, column: str, declaration: str) -> None:
    """Idempotent ``ALTER TABLE ... ADD COLUMN`` guarded by ``PRAGMA table_info``."""
    if column not in table_columns(db, table):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


# --- Migrations ------------------------------------------------------------


def _m001_base_schema(db: sqlite3.Connection) -> None:
    """The v1.1 schema, unchanged, so a v1.1 database is recognised as version 1."""
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS changes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            impact INTEGER NOT NULL,
            complexity INTEGER NOT NULL,
            criticality INTEGER NOT NULL,
            history INTEGER NOT NULL,
            risk_score REAL NOT NULL,
            risk_level TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS validations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            change_id INTEGER NOT NULL,
            check_name TEXT NOT NULL,
            status TEXT NOT NULL,
            evidence TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(change_id) REFERENCES changes(id) ON DELETE CASCADE
        )
        """
    )
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS pipeline_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            change_id INTEGER NOT NULL,
            build_status TEXT,
            approval_status TEXT,
            deployment_status TEXT,
            verification_status TEXT,
            rollback_status TEXT,
            details TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(change_id) REFERENCES changes(id) ON DELETE CASCADE
        )
        """
    )
    # The audit table deliberately has NO foreign key to changes: ON DELETE CASCADE on a
    # change must never be able to remove audit rows (they outlive what they describe).
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            change_id INTEGER,
            event TEXT NOT NULL,
            details TEXT,
            created_at TEXT NOT NULL
        )
        """
    )


def _m002_audit_append_only(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TRIGGER IF NOT EXISTS audit_no_update
        BEFORE UPDATE ON audit
        BEGIN
            SELECT RAISE(ABORT, 'audit is append-only: UPDATE is not allowed');
        END
        """
    )
    db.execute(
        """
        CREATE TRIGGER IF NOT EXISTS audit_no_delete
        BEFORE DELETE ON audit
        BEGIN
            SELECT RAISE(ABORT, 'audit is append-only: DELETE is not allowed');
        END
        """
    )


def _m003_indexes(db: sqlite3.Connection) -> None:
    db.execute("CREATE INDEX IF NOT EXISTS idx_validations_change ON validations(change_id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_pipeline_runs_change ON pipeline_runs(change_id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_audit_change ON audit(change_id)")


def _m004_approvals_and_invalidation(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS approvals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            change_id INTEGER NOT NULL,
            approver TEXT NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('APPROVED', 'REJECTED')),
            justification TEXT,
            invalidated_at TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(change_id) REFERENCES changes(id) ON DELETE CASCADE
        )
        """
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_approvals_change ON approvals(change_id)")
    # Set when a reassessment raises the tier and the check is one the new tier adds.
    add_column(db, "validations", "invalidated_at", "TEXT")


def _m005_instrumentation(db: sqlite3.Connection) -> None:
    add_column(db, "validations", "duration_ms", "INTEGER")
    add_column(db, "validations", "mode", "TEXT")
    add_column(db, "validations", "run_id", "TEXT")
    add_column(db, "pipeline_runs", "duration_ms", "INTEGER")
    db.execute("CREATE INDEX IF NOT EXISTS idx_validations_run ON validations(run_id)")
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS experiment_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            experiment TEXT NOT NULL CHECK (experiment IN ('A', 'B', 'C')),
            run_label TEXT NOT NULL,
            change_id INTEGER NOT NULL,
            risk_level TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT NOT NULL,
            checks_planned INTEGER NOT NULL,
            checks_executed INTEGER NOT NULL,
            validation_ms INTEGER NOT NULL,
            validation_outcome TEXT NOT NULL,
            deploy_attempted INTEGER NOT NULL DEFAULT 0,
            deploy_succeeded INTEGER NOT NULL DEFAULT 0,
            verification_failed INTEGER NOT NULL DEFAULT 0,
            rollback_attempted INTEGER NOT NULL DEFAULT 0,
            rollback_succeeded INTEGER NOT NULL DEFAULT 0,
            injected_defect TEXT,
            defect_detected INTEGER NOT NULL DEFAULT 0,
            injected_fault TEXT,
            service_healthy_after INTEGER,
            deploy_ms INTEGER,
            notes TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(change_id) REFERENCES changes(id) ON DELETE CASCADE
        )
        """
    )
    db.execute("CREATE INDEX IF NOT EXISTS idx_exp_change ON experiment_runs(change_id)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_exp_experiment ON experiment_runs(experiment)")
    db.execute("CREATE INDEX IF NOT EXISTS idx_exp_label ON experiment_runs(run_label)")


def _m006_security(db: sqlite3.Connection) -> None:
    db.execute(
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key_id TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('submitter', 'approver', 'admin')),
            salt TEXT NOT NULL,
            key_hash TEXT NOT NULL,
            created_at TEXT NOT NULL,
            revoked_at TEXT
        )
        """
    )
    add_column(db, "audit", "actor", "TEXT")
    add_column(db, "approvals", "key_id", "TEXT")
    add_column(db, "approvals", "on_behalf_of", "TEXT")


def _m007_policies(db: sqlite3.Connection) -> None:
    db.execute(
        "CREATE TABLE policies(id INTEGER PRIMARY KEY, config TEXT NOT NULL, "
        "actor TEXT NOT NULL, created_at TEXT NOT NULL)"
    )
    for field, default in (
        ("change_type", "General"),
        ("environment", "Staging"),
        ("component", "Application"),
        ("policy_json", "{}"),
    ):
        db.execute(f"ALTER TABLE changes ADD COLUMN {field} TEXT NOT NULL DEFAULT '{default}'")


Migration = Tuple[int, str, Callable[[sqlite3.Connection], None]]

MIGRATIONS: List[Migration] = [
    (1, "base schema (v1.1)", _m001_base_schema),
    (2, "audit append-only triggers", _m002_audit_append_only),
    (3, "foreign-key indexes", _m003_indexes),
    (4, "approvals table, validation invalidation", _m004_approvals_and_invalidation),
    (5, "timing columns, validation mode, experiment_runs", _m005_instrumentation),
    (6, "api keys, audit actor, approver key", _m006_security),
    (7, "versioned policies and change metadata", _m007_policies),
]


def schema_version(db: sqlite3.Connection) -> int:
    db.execute(
        "CREATE TABLE IF NOT EXISTS schema_version ("
        "version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
    )
    row = db.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
    return int(row["v"] or 0)


def migrate(path: Optional[str] = None) -> List[int]:
    """Apply pending migrations in order, each in its own transaction. Returns versions applied."""
    applied: List[int] = []
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode = WAL;")
        with db:
            current = schema_version(db)
        for version, name, apply in MIGRATIONS:
            if version <= current:
                continue
            with db:
                apply(db)
                db.execute(
                    "INSERT INTO schema_version (version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, now()),
                )
            applied.append(version)
    return applied


def initialize_db(path: Optional[str] = None) -> None:
    migrate(path)


def audit_event(
    db: sqlite3.Connection,
    change_id: Optional[int],
    event: str,
    details: str = "",
    actor: Optional[str] = None,
) -> None:
    """Append an audit row inside the caller's transaction (invariant 3).

    The actor defaults to the authenticated caller of the current request.
    """
    db.execute(
        "INSERT INTO audit (change_id, event, details, created_at, actor) VALUES (?, ?, ?, ?, ?)",
        (change_id, event, details, now(), actor or current_actor.get()),
    )

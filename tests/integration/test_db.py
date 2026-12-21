"""Database integrity: foreign keys, audit immutability, migrations."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app import db as dbmod


def _insert_change(conn: sqlite3.Connection) -> int:
    cursor = conn.execute(
        "INSERT INTO changes (title, description, impact, complexity, criticality, history, "
        "risk_score, risk_level, created_at) VALUES ('t','desc',1,1,1,1,1.0,'LOW','now')"
    )
    return int(cursor.lastrowid or 0)


def test_foreign_keys_enabled_on_every_connection(db_path: Path) -> None:
    with dbmod.reader() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_validation_for_missing_change_fails_at_db_level(db_path: Path) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"), dbmod.transaction() as conn:
        conn.execute(
            "INSERT INTO validations (change_id, check_name, status, created_at) "
            "VALUES (987654, 'unit_tests', 'PASSED', 'now')"
        )


def test_pipeline_for_missing_change_fails_at_db_level(db_path: Path) -> None:
    with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"), dbmod.transaction() as conn:
        conn.execute(
            "INSERT INTO pipeline_runs (change_id, build_status, created_at) "
            "VALUES (987654, 'SUCCESS', 'now')"
        )


def test_audit_update_rejected(db_path: Path) -> None:
    with dbmod.transaction() as conn:
        dbmod.audit_event(conn, None, "TEST", "original")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"), dbmod.transaction() as conn:
        conn.execute("UPDATE audit SET event = 'TAMPERED'")
    with dbmod.reader() as conn:
        assert conn.execute("SELECT event FROM audit").fetchone()["event"] == "TEST"


def test_audit_delete_rejected(db_path: Path) -> None:
    with dbmod.transaction() as conn:
        dbmod.audit_event(conn, None, "TEST", "original")
    with pytest.raises(sqlite3.IntegrityError, match="append-only"), dbmod.transaction() as conn:
        conn.execute("DELETE FROM audit")
    with dbmod.reader() as conn:
        assert conn.execute("SELECT COUNT(*) FROM audit").fetchone()[0] == 1


def test_deleting_a_change_cascades_but_keeps_audit(db_path: Path) -> None:
    with dbmod.transaction() as conn:
        cid = _insert_change(conn)
        conn.execute(
            "INSERT INTO validations (change_id, check_name, status, created_at) "
            "VALUES (?, 'unit_tests', 'PASSED', 'now')",
            (cid,),
        )
        dbmod.audit_event(conn, cid, "CHANGE_CREATED")
    with dbmod.transaction() as conn:
        conn.execute("DELETE FROM changes WHERE id = ?", (cid,))
    with dbmod.reader() as conn:
        assert conn.execute("SELECT COUNT(*) FROM validations").fetchone()[0] == 0
        assert (
            conn.execute("SELECT COUNT(*) FROM audit WHERE change_id=?", (cid,)).fetchone()[0] == 1
        )


def test_audit_table_has_no_foreign_key(db_path: Path) -> None:
    with dbmod.reader() as conn:
        assert conn.execute("PRAGMA foreign_key_list(audit)").fetchall() == []


def test_migrations_recorded_and_idempotent(db_path: Path) -> None:
    assert dbmod.migrate() == []  # already applied by the fixture
    with dbmod.reader() as conn:
        versions = [r["version"] for r in conn.execute("SELECT version FROM schema_version")]
    assert versions == [m[0] for m in dbmod.MIGRATIONS]


def test_migration_versions_are_ordered_and_unique() -> None:
    versions = [m[0] for m in dbmod.MIGRATIONS]
    assert versions == sorted(set(versions))
    assert versions[0] == 1


def test_v11_database_upgrades_in_place(isolated_env: Path) -> None:
    """A database created by the v1.1 code (no schema_version, no triggers) keeps its data."""
    conn = sqlite3.connect(str(isolated_env))
    conn.row_factory = sqlite3.Row
    dbmod._m001_base_schema(conn)
    cid = _insert_change(conn)
    conn.execute(
        "INSERT INTO audit (change_id, event, details, created_at) "
        "VALUES (?, 'CHANGE_CREATED', '', 'now')",
        (cid,),
    )
    conn.commit()
    conn.close()

    applied = dbmod.migrate()
    assert applied == [m[0] for m in dbmod.MIGRATIONS]
    with dbmod.reader() as conn:
        assert conn.execute("SELECT title FROM changes WHERE id=?", (cid,)).fetchone()[0] == "t"
    with pytest.raises(sqlite3.IntegrityError), dbmod.transaction() as conn:
        conn.execute("DELETE FROM audit")


def test_add_column_is_idempotent(db_path: Path) -> None:
    with dbmod.transaction() as conn:
        dbmod.add_column(conn, "changes", "extra_col", "TEXT")
        dbmod.add_column(conn, "changes", "extra_col", "TEXT")
        assert dbmod.table_columns(conn, "changes").count("extra_col") == 1


def test_tests_never_use_repo_database(db_path: Path) -> None:
    from app import config

    assert Path(config.db_path()).resolve() != Path("data/framework.db").resolve()
    assert Path(config.db_path()) == db_path

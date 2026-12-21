import csv
import io
import json
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

DB_PATH = os.getenv("DB_PATH", "data/framework.db")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(DB_PATH) or ".", exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON;")
    return db


def initialize_db() -> None:
    with closing(connect()) as db:
        with db:
            db.execute("""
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
            """)
            db.execute("""
            CREATE TABLE IF NOT EXISTS validations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                change_id INTEGER NOT NULL,
                check_name TEXT NOT NULL,
                status TEXT NOT NULL,
                evidence TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY(change_id) REFERENCES changes(id) ON DELETE CASCADE
            )
            """)
            db.execute("""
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
            """)
            db.execute("""
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                change_id INTEGER,
                event TEXT NOT NULL,
                details TEXT,
                created_at TEXT NOT NULL
            )
            """)


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_db()
    yield


app = FastAPI(
    title="Risk-Based Change Validation Framework",
    version="1.1.0",
    lifespan=lifespan
)


class ChangeRequest(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=5)
    impact: int = Field(ge=0, le=100)
    complexity: int = Field(ge=0, le=100)
    criticality: int = Field(ge=0, le=100)
    history: int = Field(ge=0, le=100)


class ReassessRequest(BaseModel):
    impact: Optional[int] = Field(default=None, ge=0, le=100)
    complexity: Optional[int] = Field(default=None, ge=0, le=100)
    criticality: Optional[int] = Field(default=None, ge=0, le=100)
    history: Optional[int] = Field(default=None, ge=0, le=100)


class ValidationRequest(BaseModel):
    check_name: str = Field(min_length=2, max_length=100)
    status: str
    evidence: Optional[str] = None


class PipelineRequest(BaseModel):
    build_status: str
    approval_status: str = "NOT_REQUIRED"
    deployment_status: str = "NOT_STARTED"
    verification_status: str = "NOT_STARTED"
    rollback_status: str = "NOT_REQUIRED"
    details: Optional[str] = None


def calculate_risk(impact: int, complexity: int, criticality: int, history: int) -> tuple[float, str]:
    score = (
        impact * 0.35
        + complexity * 0.25
        + criticality * 0.25
        + history * 0.15
    )
    if score >= 70:
        level = "HIGH"
    elif score >= 40:
        level = "MEDIUM"
    else:
        level = "LOW"
    return round(score, 2), level


def get_policy(level: str) -> dict:
    checks = [
        "unit_tests",
        "configuration_validation"
    ]
    if level in ("MEDIUM", "HIGH"):
        checks.extend([
            "dependency_validation",
            "integration_tests"
        ])
    if level == "HIGH":
        checks.extend([
            "expanded_smoke_tests",
            "manual_approval"
        ])
    return {
        "risk_level": level,
        "required_checks": checks,
        "manual_approval_required": level == "HIGH"
    }


def audit_event(db: sqlite3.Connection, change_id: Optional[int], event: str, details: str = "") -> None:
    db.execute(
        """
        INSERT INTO audit (change_id, event, details, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (change_id, event, details, now())
    )


def get_change_record(change_id: int) -> dict:
    with closing(connect()) as db:
        row = db.execute(
            "SELECT * FROM changes WHERE id = ?",
            (change_id,)
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Change not found")
    return dict(row)


@app.get("/")
def root():
    return {
        "project": "Risk-Based Change Validation Framework",
        "version": "1.1.0",
        "documentation": "/docs"
    }


@app.get("/api/health")
def health():
    return {
        "status": "UP",
        "timestamp": now()
    }


@app.post("/api/changes", status_code=201)
def create_change(request: ChangeRequest):
    score, level = calculate_risk(
        request.impact,
        request.complexity,
        request.criticality,
        request.history
    )
    with closing(connect()) as db:
        with db:
            cursor = db.execute(
                """
                INSERT INTO changes (
                    title, description, impact, complexity,
                    criticality, history, risk_score, risk_level, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request.title,
                    request.description,
                    request.impact,
                    request.complexity,
                    request.criticality,
                    request.history,
                    score,
                    level,
                    now()
                )
            )
            change_id = cursor.lastrowid
            audit_event(db, change_id, "CHANGE_CREATED", f"Score={score}; Level={level}")
    return {
        "change_id": change_id,
        "risk_score": score,
        "risk_level": level,
        "policy": get_policy(level)
    }


@app.get("/api/changes")
def list_changes():
    with closing(connect()) as db:
        rows = db.execute("SELECT * FROM changes ORDER BY id DESC").fetchall()
    return [dict(row) for row in rows]


@app.get("/api/changes/{change_id}")
def get_change(change_id: int):
    return get_change_record(change_id)


@app.get("/api/changes/{change_id}/policy")
def change_policy(change_id: int):
    change = get_change_record(change_id)
    return get_policy(change["risk_level"])


@app.post("/api/changes/{change_id}/reassess")
def reassess(change_id: int, request: Optional[ReassessRequest] = None):
    change = get_change_record(change_id)
    impact = request.impact if (request and request.impact is not None) else change["impact"]
    complexity = request.complexity if (request and request.complexity is not None) else change["complexity"]
    criticality = request.criticality if (request and request.criticality is not None) else change["criticality"]
    history = request.history if (request and request.history is not None) else change["history"]

    score, level = calculate_risk(impact, complexity, criticality, history)
    with closing(connect()) as db:
        with db:
            db.execute(
                """
                UPDATE changes
                SET impact=?, complexity=?, criticality=?, history=?, risk_score=?, risk_level=?
                WHERE id=?
                """,
                (impact, complexity, criticality, history, score, level, change_id)
            )
            audit_event(db, change_id, "RISK_REASSESSED", f"Score={score}; Level={level}")
    return {
        "change_id": change_id,
        "risk_score": score,
        "risk_level": level,
        "policy": get_policy(level)
    }


@app.post("/api/changes/{change_id}/validation-runs", status_code=201)
def record_validation(change_id: int, request: ValidationRequest):
    get_change_record(change_id)
    status = request.status.upper()
    if status not in ("PASSED", "FAILED", "SKIPPED"):
        raise HTTPException(status_code=400, detail="Invalid validation status")
    with closing(connect()) as db:
        with db:
            db.execute(
                """
                INSERT INTO validations (change_id, check_name, status, evidence, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (change_id, request.check_name, status, request.evidence, now())
            )
            audit_event(db, change_id, "VALIDATION_RECORDED", f"{request.check_name}: {status}")
    return {"recorded": True, "status": status}


@app.get("/api/changes/{change_id}/validation-runs")
def validation_history(change_id: int):
    get_change_record(change_id)
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT * FROM validations WHERE change_id = ? ORDER BY id DESC",
            (change_id,)
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/changes/{change_id}/pipeline-runs", status_code=201)
def record_pipeline(change_id: int, request: PipelineRequest):
    get_change_record(change_id)
    with closing(connect()) as db:
        with db:
            cursor = db.execute(
                """
                INSERT INTO pipeline_runs (
                    change_id, build_status, approval_status, deployment_status,
                    verification_status, rollback_status, details, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    change_id,
                    request.build_status,
                    request.approval_status,
                    request.deployment_status,
                    request.verification_status,
                    request.rollback_status,
                    request.details,
                    now()
                )
            )
            audit_event(db, change_id, "PIPELINE_RECORDED", json.dumps(request.model_dump()))
    return {"pipeline_run_id": cursor.lastrowid}


@app.get("/api/changes/{change_id}/pipeline-runs")
def pipeline_history(change_id: int):
    get_change_record(change_id)
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT * FROM pipeline_runs WHERE change_id = ? ORDER BY id DESC",
            (change_id,)
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/changes/{change_id}/audit")
def audit_history(change_id: int):
    get_change_record(change_id)
    with closing(connect()) as db:
        rows = db.execute(
            "SELECT * FROM audit WHERE change_id = ? ORDER BY id ASC",
            (change_id,)
        ).fetchall()
    return [dict(row) for row in rows]


@app.get("/api/reports/summary")
def report_summary():
    with closing(connect()) as db:
        total = db.execute("SELECT COUNT(*) AS n FROM changes").fetchone()["n"]
        levels = db.execute(
            "SELECT risk_level, COUNT(*) AS count FROM changes GROUP BY risk_level"
        ).fetchall()
        validations = db.execute(
            "SELECT status, COUNT(*) AS count FROM validations GROUP BY status"
        ).fetchall()
        pipelines = db.execute(
            "SELECT verification_status, COUNT(*) AS count FROM pipeline_runs GROUP BY verification_status"
        ).fetchall()
    return {
        "total_changes": total,
        "risk_distribution": {row["risk_level"]: row["count"] for row in levels},
        "validation_results": {row["status"]: row["count"] for row in validations},
        "deployment_verification": {row["verification_status"]: row["count"] for row in pipelines}
    }


@app.get("/api/reports/export")
def export_changes():
    with closing(connect()) as db:
        rows = db.execute("SELECT * FROM changes ORDER BY id ASC").fetchall()
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Title", "Risk Score", "Risk Level", "Created At"])
    for row in rows:
        writer.writerow([
            row["id"],
            row["title"],
            row["risk_score"],
            row["risk_level"],
            row["created_at"]
        ])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=change-report.csv"}
    )

"""Risk-Based Change Validation Framework: FastAPI application and routes."""

from __future__ import annotations

import csv
import io
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app import repository as repo
from app.db import initialize_db, now
from app.models import (
    VALIDATION_STATUSES,
    ChangeRequest,
    PipelineRequest,
    ReassessRequest,
    ValidationRequest,
)
from app.risk import FACTORS, calculate_risk, get_policy, required_checks

__all__ = ["app", "calculate_risk", "get_policy", "initialize_db"]

APP_VERSION = "1.2.0"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    initialize_db()
    yield


app = FastAPI(
    title="Risk-Based Change Validation Framework",
    version=APP_VERSION,
    lifespan=lifespan,
)


@app.exception_handler(repo.NotFound)
async def not_found_handler(_: Request, exc: repo.NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


def change_or_404(change_id: int) -> dict:
    return repo.get_change(change_id)


@app.get("/")
def root() -> dict:
    return {
        "project": "Risk-Based Change Validation Framework",
        "version": APP_VERSION,
        "documentation": "/docs",
    }


@app.get("/api/health")
def health() -> dict:
    return {"status": "UP", "timestamp": now()}


@app.post("/api/changes", status_code=201)
def create_change(request: ChangeRequest) -> dict:
    factors = {name: getattr(request, name) for name in FACTORS}
    score, level = calculate_risk(**factors)
    change_id = repo.insert_change(request.title, request.description, factors, score, level)
    return {
        "change_id": change_id,
        "risk_score": score,
        "risk_level": level,
        "policy": get_policy(level),
    }


@app.get("/api/changes")
def list_changes() -> list:
    return repo.list_changes()


@app.get("/api/changes/{change_id}")
def get_change(change_id: int) -> dict:
    return change_or_404(change_id)


@app.get("/api/changes/{change_id}/policy")
def change_policy(change_id: int) -> dict:
    return get_policy(change_or_404(change_id)["risk_level"])


@app.post("/api/changes/{change_id}/reassess")
def reassess(change_id: int, request: Optional[ReassessRequest] = None) -> dict:
    change = change_or_404(change_id)
    factors = {
        name: (
            getattr(request, name)
            if request is not None and getattr(request, name) is not None
            else change[name]
        )
        for name in FACTORS
    }
    score, level = calculate_risk(**factors)
    details = (
        f"Score={score}; Level={level}; "
        f"PreviousScore={change['risk_score']}; PreviousLevel={change['risk_level']}"
    )
    repo.update_change_risk(change_id, factors, score, level, details)
    return {
        "change_id": change_id,
        "risk_score": score,
        "risk_level": level,
        "policy": get_policy(level),
    }


@app.post("/api/changes/{change_id}/validation-runs", status_code=201)
def record_validation(change_id: int, request: ValidationRequest) -> dict:
    change = change_or_404(change_id)
    status = request.status.upper()
    if status not in VALIDATION_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid validation status")
    if request.check_name not in required_checks(change["risk_level"]):
        raise HTTPException(
            status_code=422,
            detail=(
                f"Check '{request.check_name}' is not part of the "
                f"{change['risk_level']} policy for change {change_id}"
            ),
        )
    repo.insert_validation(change_id, request.check_name, status, request.evidence)
    return {"recorded": True, "status": status}


@app.get("/api/changes/{change_id}/validation-runs")
def validation_history(change_id: int) -> list:
    change_or_404(change_id)
    return repo.list_validations(change_id)


@app.post("/api/changes/{change_id}/pipeline-runs", status_code=201)
def record_pipeline(change_id: int, request: PipelineRequest) -> dict:
    change_or_404(change_id)
    run_id = repo.insert_pipeline_run(change_id, request.model_dump())
    return {"pipeline_run_id": run_id}


@app.get("/api/changes/{change_id}/pipeline-runs")
def pipeline_history(change_id: int) -> list:
    change_or_404(change_id)
    return repo.list_pipeline_runs(change_id)


@app.get("/api/changes/{change_id}/audit")
def audit_history(change_id: int) -> list:
    change_or_404(change_id)
    return repo.list_audit(change_id)


@app.get("/api/reports/summary")
def report_summary() -> dict:
    return repo.summary_counts()


@app.get("/api/reports/export")
def export_changes() -> StreamingResponse:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Title", "Risk Score", "Risk Level", "Created At"])
    for row in repo.all_changes_ascending():
        writer.writerow(
            [row["id"], row["title"], row["risk_score"], row["risk_level"], row["created_at"]]
        )
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=change-report.csv"},
    )

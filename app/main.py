"""Risk-Based Change Validation Framework: FastAPI application and routes."""

from __future__ import annotations

import csv
import io
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app import gate as gatemod
from app import reports
from app import repository as repo
from app.auth import Principal, auth_enabled, require
from app.db import initialize_db, now
from app.models import (
    VALIDATION_STATUSES,
    ApprovalRequest,
    ChangeRequest,
    Experiment,
    ExperimentRunRequest,
    GateOverrideRequest,
    PipelineRequest,
    ReassessRequest,
    ValidationRequest,
)
from app.risk import (
    FACTORS,
    RISK_LEVELS,
    calculate_risk,
    get_policy,
    required_checks,
    risk_breakdown,
)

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


RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]
DASHBOARD_DIR = Path(__file__).resolve().parent / "static" / "dashboard"

# The dashboard is static (no data in it); it calls the API with a key held in memory.
app.mount("/dashboard/", StaticFiles(directory=str(DASHBOARD_DIR), html=True), name="dashboard")


@app.get("/dashboard", include_in_schema=False)
def dashboard_redirect() -> RedirectResponse:
    return RedirectResponse(url="/dashboard/")


# Role requirements (admin always passes). Writes are rate limited per API key.
READ = require()
SUBMIT = require("submitter", write=True)
APPROVE = require("approver", write=True)
ADMIN = require("admin")
ADMIN_WRITE = require("admin", write=True)


@app.exception_handler(repo.NotFound)
async def not_found_handler(_: Request, exc: repo.NotFound) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


def change_or_404(change_id: int) -> dict:
    return repo.get_change(change_id)


FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: object) -> object:
    """Neutralise spreadsheet formula injection (OWASP): prefix risky text with a quote."""
    if isinstance(value, str) and value.startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


@app.get("/")
def root() -> dict:
    return {
        "project": "Risk-Based Change Validation Framework",
        "version": APP_VERSION,
        "documentation": "/docs",
        "dashboard": "/dashboard",
    }


@app.get("/api/health")
def health() -> dict:
    return {"status": "UP", "timestamp": now()}


@app.post("/api/changes", status_code=201, dependencies=[Depends(SUBMIT)])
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


@app.get("/api/changes", dependencies=[Depends(READ)])
def list_changes(
    risk_level: Optional[RiskLevel] = None,
    page: Optional[int] = Query(default=None, ge=1),
    page_size: Optional[int] = Query(default=None, ge=1, le=100),
    sort: Literal["id", "created_at", "risk_score", "title"] = "id",
    order: Literal["asc", "desc"] = "desc",
) -> Any:
    """Without ``page``/``page_size`` this returns the plain list, as in v1.1 (optionally
    filtered by ``risk_level``). With either, it returns a page envelope whose items also
    carry the gate decision and the factor breakdown (used by the dashboard)."""
    descending = order == "desc"
    if page is None and page_size is None:
        return repo.list_changes(risk_level, sort=sort, descending=descending)
    page, page_size = page or 1, page_size or 20
    items = repo.list_changes(
        risk_level,
        limit=page_size,
        offset=(page - 1) * page_size,
        sort=sort,
        descending=descending,
    )
    for item in items:
        gate = gatemod.evaluate(item)
        item["gate"] = {"allowed": gate["allowed"], "reasons": gate["reasons"]}
        item["breakdown"] = breakdown_of(item)
    total = repo.count_changes(risk_level)
    return {
        "items": items,
        "page": page,
        "page_size": page_size,
        "total": total,
        "pages": (total + page_size - 1) // page_size,
    }


def breakdown_of(change: dict) -> dict:
    return risk_breakdown(*(change[f] for f in FACTORS))


@app.get("/api/changes/{change_id}", dependencies=[Depends(READ)])
def get_change(change_id: int) -> dict:
    return change_or_404(change_id)


@app.get("/api/changes/{change_id}/breakdown", dependencies=[Depends(READ)])
def change_breakdown(change_id: int) -> dict:
    """Weighted contribution of each factor to the risk score."""
    return breakdown_of(change_or_404(change_id))


@app.get("/api/changes/{change_id}/policy", dependencies=[Depends(READ)])
def change_policy(change_id: int) -> dict:
    return get_policy(change_or_404(change_id)["risk_level"])


@app.post("/api/changes/{change_id}/reassess", dependencies=[Depends(SUBMIT)])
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
    old_level = change["risk_level"]
    raised = RISK_LEVELS.index(level) > RISK_LEVELS.index(old_level)
    added = (
        [c for c in required_checks(level) if c not in required_checks(old_level)] if raised else []
    )
    details = json.dumps(
        {
            "old_score": change["risk_score"],
            "old_level": old_level,
            "new_score": score,
            "new_level": level,
            "tier_changed": level != old_level,
            "invalidated_checks": added,
        }
    )
    repo.update_change_risk(change_id, factors, score, level, details, added)
    return {
        "change_id": change_id,
        "risk_score": score,
        "risk_level": level,
        "policy": get_policy(level),
        "previous_risk_level": old_level,
        "invalidated_checks": added,
    }


@app.post(
    "/api/changes/{change_id}/validation-runs", status_code=201, dependencies=[Depends(SUBMIT)]
)
def record_validation(change_id: int, request: ValidationRequest) -> dict:
    change = change_or_404(change_id)
    status = request.status.upper()
    if status not in VALIDATION_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid validation status")
    outside_policy = request.check_name not in required_checks(change["risk_level"])
    if outside_policy and request.mode != "conventional":
        raise HTTPException(
            status_code=422,
            detail=(
                f"Check '{request.check_name}' is not part of the "
                f"{change['risk_level']} policy for change {change_id}"
            ),
        )
    repo.insert_validation(
        change_id,
        request.check_name,
        status,
        request.evidence,
        request.duration_ms,
        request.mode,
        request.run_id,
    )
    return {"recorded": True, "status": status}


@app.get("/api/changes/{change_id}/validation-runs", dependencies=[Depends(READ)])
def validation_history(change_id: int) -> list:
    change_or_404(change_id)
    return repo.list_validations(change_id)


@app.post("/api/changes/{change_id}/pipeline-runs", status_code=201, dependencies=[Depends(SUBMIT)])
def record_pipeline(change_id: int, request: PipelineRequest) -> dict:
    change_or_404(change_id)
    run_id = repo.insert_pipeline_run(change_id, request.model_dump())
    return {"pipeline_run_id": run_id}


@app.get("/api/changes/{change_id}/pipeline-runs", dependencies=[Depends(READ)])
def pipeline_history(change_id: int) -> list:
    change_or_404(change_id)
    return repo.list_pipeline_runs(change_id)


@app.get("/api/changes/{change_id}/audit", dependencies=[Depends(READ)])
def audit_history(change_id: int) -> list:
    change_or_404(change_id)
    return repo.list_audit(change_id)


@app.post("/api/changes/{change_id}/approvals", status_code=201)
def create_approval(
    change_id: int, request: ApprovalRequest, principal: Principal = Depends(APPROVE)
) -> dict:
    """The approver is the authenticated principal, never a name from the body.

    In the development profile (AUTH_ENABLED=false) there is no principal, so the body's
    ``approver`` is used and is required.
    """
    change_or_404(change_id)
    if auth_enabled():
        approver, key_id = principal.name, principal.key_id
        on_behalf_of = request.on_behalf_of or (
            request.approver if request.approver and request.approver != principal.name else None
        )
    else:
        if not request.approver:
            raise HTTPException(status_code=422, detail="approver is required when auth is off")
        approver, key_id, on_behalf_of = request.approver, None, request.on_behalf_of
    return repo.insert_approval(
        change_id, approver, request.decision, request.justification, key_id, on_behalf_of
    )


@app.get("/api/changes/{change_id}/approvals", dependencies=[Depends(READ)])
def approval_history(change_id: int) -> list:
    change_or_404(change_id)
    return repo.list_approvals(change_id)


@app.get("/api/changes/{change_id}/gate", dependencies=[Depends(READ)])
def deployment_gate(change_id: int) -> dict:
    return gatemod.evaluate(change_or_404(change_id))


@app.post("/api/changes/{change_id}/gate-overrides", status_code=201)
def override_gate(
    change_id: int, request: GateOverrideRequest, principal: Principal = Depends(ADMIN_WRITE)
) -> dict:
    """Record a deliberate bypass of a closed gate. Writes a GATE_OVERRIDDEN audit event."""
    gate = gatemod.evaluate(change_or_404(change_id))
    actor = principal.name if auth_enabled() else (request.actor or principal.name)
    repo.record_gate_override(change_id, actor, request.reason, gate)
    return {"overridden": True, "gate": gate}


@app.get("/api/reports/summary", dependencies=[Depends(READ)])
def report_summary() -> dict:
    summary = repo.summary_counts()
    summary.update(reports.validation_averages(repo.validation_runs_by_tier()))
    return summary


@app.post("/api/experiment-runs", status_code=201, dependencies=[Depends(SUBMIT)])
def record_experiment_run(request: ExperimentRunRequest) -> dict:
    change = change_or_404(request.change_id)
    fields = request.model_dump()
    fields["risk_level"] = change["risk_level"]
    return {"experiment_run_id": repo.insert_experiment_run(fields)}


@app.get("/api/experiment-runs", dependencies=[Depends(READ)])
def list_experiment_runs(
    experiment: Optional[Experiment] = None, run_label: Optional[str] = None
) -> list:
    return repo.list_experiment_runs(experiment, run_label)


@app.get("/api/reports/experiments", dependencies=[Depends(READ)])
def report_experiments(run_label: Optional[str] = None) -> dict:
    report = reports.experiments_report(repo.list_experiment_runs(None, run_label))
    report["run_label"] = run_label
    return report


@app.get("/api/reports/export", dependencies=[Depends(ADMIN)])
def export_changes() -> StreamingResponse:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["ID", "Title", "Risk Score", "Risk Level", "Created At"])
    for row in repo.all_changes_ascending():
        writer.writerow(
            [
                row["id"],
                csv_safe(row["title"]),
                row["risk_score"],
                row["risk_level"],
                csv_safe(row["created_at"]),
            ]
        )
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=change-report.csv"},
    )

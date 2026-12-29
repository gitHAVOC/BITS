"""Risk-Based Change Validation Framework: FastAPI application and routes."""

from __future__ import annotations

import csv
import inspect
import io
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, Literal, Optional

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from app import gate as gatemod
from app import jobs as jobsmod
from app import reports, settings
from app import repository as repo
from app.auth import Principal, auth_enabled, require
from app.db import initialize_db, now, reader
from app.models import (
    VALIDATION_STATUSES,
    ApprovalRequest,
    ChangeRequest,
    ChangeType,
    Experiment,
    ExperimentRunRequest,
    GateOverrideRequest,
    JobRequest,
    PipelineRequest,
    ReassessRequest,
    ValidationRequest,
)
from app.risk import (
    FACTORS,
    RISK_LEVELS,
    calculate_risk,
    get_policy,
    risk_breakdown,
)

__all__ = ["app", "calculate_risk", "get_policy", "initialize_db"]

APP_VERSION = "2.0.0"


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
CONSOLE_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"

# Optional CORS for a separately hosted console (the Vite dev server uses a proxy instead).
# Browsers send the origin without a trailing slash; accept "https://x.io/" as "https://x.io".
_cors = [o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
# Chrome's Private Network Access: a public https page (the console on GitHub Pages) may call
# this API on 127.0.0.1 only if the preflight allows it. Starlette 1.x handles that itself
# (`allow_private_network`, and answers 400 when it is off); older Starlette ignores the
# request header, so there a small middleware adds the response header instead.
_native_pna = "allow_private_network" in inspect.signature(CORSMiddleware.__init__).parameters
if _cors:
    _cors_options: Dict[str, Any] = {
        "allow_origins": _cors,
        "allow_methods": ["GET", "POST"],
        "allow_headers": ["X-API-Key", "Content-Type"],
    }
    if _native_pna:
        _cors_options["allow_private_network"] = True
    app.add_middleware(CORSMiddleware, **_cors_options)

    if not _native_pna:

        @app.middleware("http")
        async def private_network_access(request: Request, call_next: Any) -> Any:
            """Added after CORSMiddleware, so it wraps it and can add the header to the
            preflight response."""
            response = await call_next(request)
            if (
                request.method == "OPTIONS"
                and request.headers.get("access-control-request-private-network") == "true"
                and request.headers.get("origin") in _cors
            ):
                response.headers["Access-Control-Allow-Private-Network"] = "true"
            return response


# The test console (frontend/), once built with `npm run build`, is served at /console.
if CONSOLE_DIR.is_dir():
    app.mount("/console/", StaticFiles(directory=str(CONSOLE_DIR), html=True), name="console")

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
    config = settings.current()
    risk = risk_breakdown(**factors, config=config)
    score, level = risk["risk_score"], risk["risk_level"]
    change_id = repo.insert_change(
        request.title,
        request.description,
        factors,
        score,
        level,
        {
            "change_type": request.change_type,
            "environment": request.environment,
            "component": request.component,
            "policy_json": json.dumps(config),
        },
    )
    return {
        "change_id": change_id,
        "risk_score": score,
        "risk_level": level,
        "policy": settings.policy(level, request.change_type, config),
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
    return {
        **risk_breakdown(*(change[f] for f in FACTORS), config=settings.snapshot(change)),
        "policy": settings.for_change(change),
    }


@app.get("/api/changes/{change_id}", dependencies=[Depends(READ)])
def get_change(change_id: int) -> dict:
    return change_or_404(change_id)


@app.get("/api/changes/{change_id}/breakdown", dependencies=[Depends(READ)])
def change_breakdown(change_id: int) -> dict:
    """Weighted contribution of each factor to the risk score."""
    return breakdown_of(change_or_404(change_id))


@app.get("/api/changes/{change_id}/policy", dependencies=[Depends(READ)])
def change_policy(change_id: int) -> dict:
    return settings.for_change(change_or_404(change_id))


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
    risk = risk_breakdown(**factors, config=settings.snapshot(change))
    score, level = risk["risk_score"], risk["risk_level"]
    policy = settings.for_change({**change, "risk_level": level})
    old_level = change["risk_level"]
    raised = RISK_LEVELS.index(level) > RISK_LEVELS.index(old_level)
    added = (
        [
            c
            for c in policy["required_checks"]
            if c not in settings.for_change(change)["required_checks"]
        ]
        if raised
        else []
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
        "policy": policy,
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
    outside_policy = request.check_name not in settings.for_change(change)["required_checks"]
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


# --- Test console support -----------------------------------------------------------------


@app.get("/api/config")
def console_config() -> dict:
    """Public, non-sensitive settings the console needs before the user enters a key."""
    from app.models import VALIDATION_STATUSES
    from app.risk import CHECK_NAMES, POLICY

    config = settings.current()

    return {
        "version": APP_VERSION,
        "auth_enabled": auth_enabled(),
        "jobs_enabled": jobsmod.jobs_enabled(),
        "sample_app_url": jobsmod.sample_app_url(),
        "weights": {k: v / 100 for k, v in config["weights"].items()},
        "thresholds": config["thresholds"],
        "policy": {tier: list(checks) for tier, checks in POLICY.items()},
        "check_names": list(CHECK_NAMES),
        "validation_statuses": list(VALIDATION_STATUSES),
        "fault_modes": ["bad-health", "bad-version", "slow", "crash"],
        "adapters": ["local", "artifact"],
        "exit_codes": jobsmod.EXIT_MEANINGS,
    }


@app.get("/api/settings")
def policy_history(principal: Principal = Depends(READ)) -> dict:
    with reader() as db:
        rows = db.execute("SELECT * FROM policies ORDER BY id DESC LIMIT 50").fetchall()
    return {
        "active": settings.current(),
        "defaults": settings.DEFAULT,
        "editable": auth_enabled() and principal.role == "admin",
        "history": [{**dict(r), "config": json.loads(r["config"])} for r in rows],
    }


@app.post("/api/settings")
def publish_policy(body: settings.Settings, principal: Principal = Depends(ADMIN_WRITE)) -> dict:
    if not auth_enabled():
        raise HTTPException(403, "Policy publishing requires authenticated administration")
    settings.save(body, principal.name)
    return settings.current()


@app.get("/api/reports/pipelines", dependencies=[Depends(READ)])
def recent_pipelines() -> list:
    with reader() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT p.*, c.title FROM pipeline_runs p "
                "JOIN changes c ON c.id=p.change_id ORDER BY p.id DESC LIMIT 100"
            )
        ]


@app.get("/api/whoami")
def whoami(principal: Principal = Depends(READ)) -> dict:
    return {
        "name": principal.name,
        "role": principal.role,
        "key_id": principal.key_id,
        "auth_enabled": auth_enabled(),
    }


@app.get("/api/risk/preview")
def risk_preview(
    change_id: Optional[int] = None,
    change_type: ChangeType = "General",
    impact: int = Query(ge=0, le=100),
    complexity: int = Query(ge=0, le=100),
    criticality: int = Query(ge=0, le=100),
    history: int = Query(ge=0, le=100),
) -> dict:
    """Score a factor set without registering anything (same engine as POST /api/changes)."""
    if change_id is not None:
        saved = change_or_404(change_id)
        config = settings.snapshot(saved)
        change_type = saved["change_type"]
    else:
        config = settings.current()
    breakdown = risk_breakdown(impact, complexity, criticality, history, config=config)
    breakdown["policy"] = settings.policy(breakdown["risk_level"], change_type, config)
    return breakdown


@app.get("/api/target", dependencies=[Depends(READ)])
def target_status() -> dict:
    """The deployment target as the console sees it: live /health plus local deploy state."""
    import httpx

    from scripts.adapters.local import read_file, version_file

    url = jobsmod.sample_app_url()
    result: dict = {
        "url": url,
        "reachable": False,
        "http_status": None,
        "status": None,
        "version": None,
    }
    try:
        response = httpx.get(f"{url.rstrip('/')}/health", timeout=2.0)
        result["reachable"] = True
        result["http_status"] = response.status_code
        if response.headers.get("content-type", "").startswith("application/json"):
            body = response.json()
            result["status"], result["version"] = body.get("status"), body.get("version")
    except httpx.HTTPError as exc:
        result["error"] = type(exc).__name__
    root = os.getenv("ARTIFACT_ROOT")
    marker = str(Path(root) / "current" / "VERSION") if root else version_file()
    result["deployed_version"] = read_file(marker, "v1")
    history_path = os.environ.get("VERSION_HISTORY_FILE", "data/version_history.txt")
    lines: list = []
    if os.path.exists(history_path):
        with open(history_path, encoding="utf-8") as handle:
            lines = [line.rstrip("\n").split("\t") for line in handle if line.strip()]
    result["history"] = [
        {"at": p[0], "action": p[1], "transition": p[2], "result": p[3] if len(p) > 3 else ""}
        for p in lines[-15:]
    ][::-1]
    return result


def _jobs_or_403() -> None:
    if not jobsmod.jobs_enabled():
        raise HTTPException(
            status_code=403,
            detail="Jobs are disabled on this server (start it with JOBS_ENABLED=true)",
        )


@app.post("/api/jobs", status_code=202)
def submit_job(
    request: JobRequest, http_request: Request, principal: Principal = Depends(SUBMIT)
) -> dict:
    """Run validate.py or deploy.py as the caller, exactly as the Jenkins pipeline does."""
    _jobs_or_403()
    if request.change_id is not None:
        change_or_404(request.change_id)
    if auth_enabled() and principal.role != "admin" and (request.kind != "validate" or request.force):
        raise HTTPException(status_code=403, detail="Only admins may deploy or override gates")
    params = request.model_dump()
    params["version"] = request.effective_version()
    api_url = os.environ.get("JOBS_API_URL")
    if not api_url:
        host, port = http_request.scope.get("server") or ("127.0.0.1", 8000)
        api_url = f"http://{host}:{port}"
    api_key = http_request.headers.get("X-API-Key") if auth_enabled() else None
    job = jobsmod.manager.submit(request.kind, params, api_url, principal.name, api_key)
    repo.record_job_submission(request.change_id, job.id, request.kind, params)
    return job.public()


@app.get("/api/jobs", dependencies=[Depends(READ)])
def list_jobs(
    change_id: Optional[int] = None, limit: int = Query(default=50, ge=1, le=200)
) -> list:
    return [j.public(with_output=False) for j in jobsmod.manager.list(change_id, limit)]


@app.get("/api/jobs/{job_id}", dependencies=[Depends(READ)])
def get_job(job_id: int) -> dict:
    job = jobsmod.manager.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job.public()

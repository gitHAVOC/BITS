"""Request models. Fixed vocabularies are ``Literal`` types, so unknown values get a 422.

Annotations use ``Optional[...]`` rather than ``X | None`` because Pydantic evaluates them at
runtime and the project must run on Python 3.9 (docs/DECISIONS.md D-001).
"""

from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

CheckName = Literal[
    "unit_tests",
    "configuration_validation",
    "dependency_validation",
    "integration_tests",
    "expanded_smoke_tests",
    "manual_approval",
]
VALIDATION_STATUSES = ("PASSED", "FAILED", "SKIPPED")

BuildStatus = Literal["SUCCESS", "FAILED", "ABORTED", "UNSTABLE", "NOT_STARTED"]
ApprovalStatus = Literal["NOT_REQUIRED", "PENDING", "APPROVED", "REJECTED"]
DeploymentStatus = Literal["NOT_STARTED", "SUCCESS", "FAILED", "SKIPPED", "BLOCKED"]
VerificationStatus = Literal["NOT_STARTED", "PASSED", "FAILED", "SKIPPED"]
RollbackStatus = Literal["NOT_REQUIRED", "ATTEMPTED", "SUCCESS", "FAILED"]


ChangeType = Literal[
    "General", "Feature", "Bug fix", "Configuration", "Database", "Dependency", "Security"
]


class ChangeRequest(BaseModel):
    change_type: ChangeType = "General"
    environment: Literal["Development", "Testing", "Staging"] = "Staging"
    component: str = Field(default="Application", min_length=1, max_length=80)
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=5, max_length=5000)
    impact: int = Field(ge=0, le=100, strict=True)
    complexity: int = Field(ge=0, le=100, strict=True)
    criticality: int = Field(ge=0, le=100, strict=True)
    history: int = Field(ge=0, le=100, strict=True)


class ReassessRequest(BaseModel):
    impact: Optional[int] = Field(default=None, ge=0, le=100, strict=True)
    complexity: Optional[int] = Field(default=None, ge=0, le=100, strict=True)
    criticality: Optional[int] = Field(default=None, ge=0, le=100, strict=True)
    history: Optional[int] = Field(default=None, ge=0, le=100, strict=True)


ValidationMode = Literal["risk-based", "conventional"]


class ValidationRequest(BaseModel):
    check_name: CheckName
    # Kept as a case-insensitive string for backward compatibility: v1.1 accepted
    # "passed" and answered an unknown status with HTTP 400 (not 422). See D-004.
    status: str = Field(json_schema_extra={"enum": list(VALIDATION_STATUSES)})
    evidence: Optional[str] = Field(default=None, max_length=20000)
    duration_ms: Optional[int] = Field(default=None, ge=0)
    # Set by scripts/validate.py. "conventional" (Experiment A baseline) may record checks
    # outside the change's policy; anything else must stay inside it.
    mode: Optional[ValidationMode] = None
    run_id: Optional[str] = Field(default=None, max_length=64)


Decision = Literal["APPROVED", "REJECTED"]


class ApprovalRequest(BaseModel):
    # Ignored when auth is enabled: the approver is the authenticated principal. A different
    # name given here is kept as ``on_behalf_of`` (e.g. the Jenkins user who clicked Approve).
    approver: Optional[str] = Field(default=None, min_length=1, max_length=100)
    on_behalf_of: Optional[str] = Field(default=None, min_length=1, max_length=100)
    decision: Decision
    justification: Optional[str] = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def rejection_needs_justification(self) -> ApprovalRequest:
        if self.decision == "REJECTED" and not (self.justification or "").strip():
            raise ValueError("justification is required when decision is REJECTED")
        return self


class GateOverrideRequest(BaseModel):
    actor: Optional[str] = Field(default=None, min_length=1, max_length=100)
    reason: str = Field(min_length=10, max_length=2000)


class PipelineRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    build_status: BuildStatus
    approval_status: ApprovalStatus = "NOT_REQUIRED"
    deployment_status: DeploymentStatus = "NOT_STARTED"
    verification_status: VerificationStatus = "NOT_STARTED"
    rollback_status: RollbackStatus = "NOT_REQUIRED"
    details: Optional[str] = Field(default=None, max_length=2000)
    duration_ms: Optional[int] = Field(default=None, ge=0)


JobKind = Literal["validate", "deploy", "rollback", "verify"]
FaultMode = Literal["bad-health", "bad-version", "slow", "crash"]
VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,47}$"


class JobRequest(BaseModel):
    """A console request to run validate.py or deploy.py on the caller's behalf."""

    kind: JobKind
    change_id: Optional[int] = Field(default=None, ge=1)
    mode: Optional[ValidationMode] = None
    inject_failure: List[CheckName] = Field(default_factory=list, max_length=6)
    version: Optional[str] = Field(default=None, pattern=VERSION_PATTERN)
    # Release a deliberately faulty build: the version becomes "<version>-fault-<mode>".
    fault: Optional[FaultMode] = None
    adapter: Literal["local", "artifact"] = "local"
    force: bool = False
    reason: Optional[str] = Field(default=None, min_length=10, max_length=500)

    @model_validator(mode="after")
    def check_combination(self) -> JobRequest:
        if self.kind == "validate" and self.change_id is None:
            raise ValueError("validate needs change_id")
        if self.kind == "deploy" and not self.version:
            raise ValueError("deploy needs version")
        if self.fault and self.kind != "deploy":
            raise ValueError("fault only applies to deploy")
        if self.inject_failure and self.kind != "validate":
            raise ValueError("inject_failure only applies to validate")
        if self.force and (self.kind != "deploy" or self.change_id is None or not self.reason):
            raise ValueError("force needs a deploy with change_id and a reason")
        return self

    def effective_version(self) -> Optional[str]:
        if self.version and self.fault:
            return f"{self.version}-fault-{self.fault}"
        return self.version


Experiment = Literal["A", "B", "C"]
ValidationOutcome = Literal["PASSED", "FAILED", "NOT_RUN"]


class ExperimentRunRequest(BaseModel):
    experiment: Experiment
    run_label: str = Field(min_length=1, max_length=100)
    change_id: int
    started_at: str = Field(min_length=10, max_length=40)
    finished_at: str = Field(min_length=10, max_length=40)
    checks_planned: int = Field(ge=0)
    checks_executed: int = Field(ge=0)
    validation_ms: int = Field(ge=0)
    validation_outcome: ValidationOutcome
    deploy_attempted: bool = False
    deploy_succeeded: bool = False
    verification_failed: bool = False
    rollback_attempted: bool = False
    rollback_succeeded: bool = False
    injected_defect: Optional[CheckName] = None
    defect_detected: bool = False
    injected_fault: Optional[str] = Field(default=None, max_length=40)
    service_healthy_after: Optional[bool] = None
    deploy_ms: Optional[int] = Field(default=None, ge=0)
    notes: Optional[str] = Field(default=None, max_length=2000)

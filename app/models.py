"""Request models. Fixed vocabularies are ``Literal`` types, so unknown values get a 422.

Annotations use ``Optional[...]`` rather than ``X | None`` because Pydantic evaluates them at
runtime and the project must run on Python 3.9 (docs/DECISIONS.md D-001).
"""

from __future__ import annotations

from typing import Literal, Optional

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


class ChangeRequest(BaseModel):
    title: str = Field(min_length=3, max_length=150)
    description: str = Field(min_length=5)
    impact: int = Field(ge=0, le=100, strict=True)
    complexity: int = Field(ge=0, le=100, strict=True)
    criticality: int = Field(ge=0, le=100, strict=True)
    history: int = Field(ge=0, le=100, strict=True)


class ReassessRequest(BaseModel):
    impact: Optional[int] = Field(default=None, ge=0, le=100, strict=True)
    complexity: Optional[int] = Field(default=None, ge=0, le=100, strict=True)
    criticality: Optional[int] = Field(default=None, ge=0, le=100, strict=True)
    history: Optional[int] = Field(default=None, ge=0, le=100, strict=True)


class ValidationRequest(BaseModel):
    check_name: CheckName
    # Kept as a case-insensitive string for backward compatibility: v1.1 accepted
    # "passed" and answered an unknown status with HTTP 400 (not 422). See D-004.
    status: str = Field(json_schema_extra={"enum": list(VALIDATION_STATUSES)})
    evidence: Optional[str] = None


Decision = Literal["APPROVED", "REJECTED"]


class ApprovalRequest(BaseModel):
    approver: str = Field(min_length=1, max_length=100)
    decision: Decision
    justification: Optional[str] = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def rejection_needs_justification(self) -> ApprovalRequest:
        if self.decision == "REJECTED" and not (self.justification or "").strip():
            raise ValueError("justification is required when decision is REJECTED")
        return self


class GateOverrideRequest(BaseModel):
    actor: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=10, max_length=2000)


class PipelineRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    build_status: BuildStatus
    approval_status: ApprovalStatus = "NOT_REQUIRED"
    deployment_status: DeploymentStatus = "NOT_STARTED"
    verification_status: VerificationStatus = "NOT_STARTED"
    rollback_status: RollbackStatus = "NOT_REQUIRED"
    details: Optional[str] = None

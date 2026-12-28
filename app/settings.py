"""Immutable policy revisions. Changes pin the effective configuration on creation."""

import json
from typing import Dict, List

from pydantic import BaseModel, ConfigDict, StrictInt, model_validator

from app.db import audit_event, now, reader, transaction
from app.risk import CHECK_NAMES, FACTORS, THRESHOLDS, WEIGHT_PERCENT, get_policy

RULES = {
    "General": [],
    "Feature": ["expanded_smoke_tests"],
    "Bug fix": ["integration_tests"],
    "Configuration": ["configuration_validation"],
    "Database": ["integration_tests"],
    "Dependency": ["dependency_validation"],
    "Security": ["dependency_validation", "integration_tests", "expanded_smoke_tests"],
}
DEFAULT: dict = {"weights": WEIGHT_PERCENT, "thresholds": THRESHOLDS, "rules": RULES}


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weights: Dict[str, StrictInt]
    thresholds: Dict[str, StrictInt]
    rules: Dict[str, List[str]]

    @model_validator(mode="after")
    def validate_rules(self) -> "Settings":
        if (
            set(self.weights) != set(FACTORS)
            or min(self.weights.values()) < 0
            or sum(self.weights.values()) != 100
        ):
            raise ValueError("Non-negative weights must total 100")
        if (
            set(self.thresholds) != {"MEDIUM", "HIGH"}
            or not 0 < self.thresholds["MEDIUM"] < self.thresholds["HIGH"] <= 100
        ):
            raise ValueError("Require 0 < MEDIUM < HIGH <= 100")
        if set(self.rules) != set(RULES) or any(
            set(row) - set(CHECK_NAMES[:-1]) for row in self.rules.values()
        ):
            raise ValueError("Use registered types and automated checks only")
        return self


def current() -> dict:
    with reader() as db:
        row = db.execute("SELECT id, config FROM policies ORDER BY id DESC LIMIT 1").fetchone()
    return {"revision": row[0], **json.loads(row[1])} if row else {"revision": 0, **DEFAULT}


def save(settings: Settings, actor: str) -> None:
    data = settings.model_dump_json()
    with transaction() as db:
        row = db.execute(
            "INSERT INTO policies(config, actor, created_at) VALUES (?,?,?)", (data, actor, now())
        )
        audit_event(db, None, "POLICY_PUBLISHED", str(row.lastrowid), actor)


def snapshot(change: dict) -> dict:
    return json.loads(change.get("policy_json") or "{}") or {"revision": 0, **DEFAULT}


def policy(level: str, kind: str, config: dict) -> dict:
    result = get_policy(level)
    base = result["required_checks"]
    extra = config["rules"][kind]
    result["required_checks"] = [c for c in CHECK_NAMES if c in base or c in extra]
    result["reasons"] = {
        c: f"Mandatory for {level}"
        if c in base
        else f"Required by {kind}"
        if c in extra
        else f"Skipped for {level} / {kind}"
        for c in CHECK_NAMES
    }
    result["revision"] = config["revision"]
    return result


def for_change(change: dict) -> dict:
    return policy(change["risk_level"], change.get("change_type", "General"), snapshot(change))

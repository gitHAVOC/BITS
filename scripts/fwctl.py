"""Framework API helper for CI pipelines.

Builds JSON payloads in Python so shell quoting can never break them (replaces hand-escaped
``curl -d '...'`` strings in the Jenkinsfile). Prints one line; exits non-zero on error.

    python scripts/fwctl.py policy --change-id 1 --field risk_level
    python scripts/fwctl.py record-pipeline --change-id 1 --build-status SUCCESS ...
    python scripts/fwctl.py gate --change-id 1              # exit 0 open, 3 closed
    python scripts/fwctl.py approve --change-id 1 --approver alice --decision APPROVED
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts._common import ApiClient, ScriptError, framework_url


def cmd_policy(api: ApiClient, args: argparse.Namespace) -> int:
    policy = api.get(f"/api/changes/{args.change_id}/policy")
    if args.field:
        value = policy[args.field]
        print(",".join(value) if isinstance(value, list) else value)
    else:
        print(json.dumps(policy))
    return 0


def cmd_record_pipeline(api: ApiClient, args: argparse.Namespace) -> int:
    payload = {
        "build_status": args.build_status,
        "approval_status": args.approval_status,
        "deployment_status": args.deployment_status,
        "verification_status": args.verification_status,
        "rollback_status": args.rollback_status,
        "details": args.details,
        "duration_ms": args.duration_ms,
    }
    result = api.post(f"/api/changes/{args.change_id}/pipeline-runs", payload)
    print(f"pipeline run recorded: {result['pipeline_run_id']}")
    return 0


def cmd_gate(api: ApiClient, args: argparse.Namespace) -> int:
    """Exit 0 if the gate is open, 3 if closed (same code as deploy.py)."""
    gate = api.get(f"/api/changes/{args.change_id}/gate")
    if gate["allowed"]:
        print(f"gate open: change {args.change_id} ({gate['risk_level']})")
        return 0
    print(f"gate closed: change {args.change_id}: {'; '.join(gate['reasons'])}")
    return 3


def cmd_approve(api: ApiClient, args: argparse.Namespace) -> int:
    # Free text from humans (Jenkins input) arrives via environment variables so it never
    # passes through shell quoting.
    approver = args.approver or os.environ.get("APPROVAL_APPROVER")
    justification = args.justification or os.environ.get("APPROVAL_JUSTIFICATION") or None
    if not approver:
        raise ScriptError("approver missing: pass --approver or set APPROVAL_APPROVER")
    payload = {
        "approver": approver,
        "decision": args.decision,
        "justification": justification,
    }
    result = api.post(f"/api/changes/{args.change_id}/approvals", payload)
    print(f"approval recorded: {result['id']} {result['decision']} by {result['approver']}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Framework API helper")
    parser.add_argument("--api-url", help="framework base URL (overrides FRAMEWORK_URL)")
    sub = parser.add_subparsers(dest="command", required=True)

    policy = sub.add_parser("policy", help="print a change's policy (or one field)")
    policy.add_argument("--change-id", type=int, required=True)
    policy.add_argument(
        "--field", choices=["risk_level", "required_checks", "manual_approval_required"]
    )
    policy.set_defaults(func=cmd_policy)

    pipe = sub.add_parser("record-pipeline", help="record a pipeline run")
    pipe.add_argument("--change-id", type=int, required=True)
    pipe.add_argument("--build-status", required=True)
    pipe.add_argument("--approval-status", default="NOT_REQUIRED")
    pipe.add_argument("--deployment-status", default="NOT_STARTED")
    pipe.add_argument("--verification-status", default="NOT_STARTED")
    pipe.add_argument("--rollback-status", default="NOT_REQUIRED")
    pipe.add_argument("--details", default=None)
    pipe.add_argument("--duration-ms", type=int, default=None)
    pipe.set_defaults(func=cmd_record_pipeline)
    gate = sub.add_parser("gate", help="exit 0 if the deployment gate is open, 3 if closed")
    gate.add_argument("--change-id", type=int, required=True)
    gate.set_defaults(func=cmd_gate)

    appr = sub.add_parser("approve", help="record an approval decision")
    appr.add_argument("--change-id", type=int, required=True)
    appr.add_argument("--approver", help="default: $APPROVAL_APPROVER")
    appr.add_argument("--decision", choices=["APPROVED", "REJECTED"], required=True)
    appr.add_argument("--justification", default=None, help="default: $APPROVAL_JUSTIFICATION")
    appr.set_defaults(func=cmd_approve)
    return parser


def main(argv: Optional[Sequence[str]] = None, http: Any = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(ApiClient(framework_url(args.api_url), http), args))
    except ScriptError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())

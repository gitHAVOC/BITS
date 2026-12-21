"""Framework API helper for CI pipelines.

Builds JSON payloads in Python so shell quoting can never break them (replaces hand-escaped
``curl -d '...'`` strings in the Jenkinsfile). Prints one line; exits non-zero on error.

    python scripts/fwctl.py policy --change-id 1 --field risk_level
    python scripts/fwctl.py record-pipeline --change-id 1 --build-status SUCCESS ...
"""

from __future__ import annotations

import argparse
import json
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
    }
    result = api.post(f"/api/changes/{args.change_id}/pipeline-runs", payload)
    print(f"pipeline run recorded: {result['pipeline_run_id']}")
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
    pipe.set_defaults(func=cmd_record_pipeline)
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

"""Manage framework API keys (writes directly to the framework database, DB_PATH).

    python scripts/manage_keys.py create --name jenkins --role submitter
    python scripts/manage_keys.py list
    python scripts/manage_keys.py revoke <key_id>

The full key is printed once, at creation. Only a salted hash is stored.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path
from typing import Optional, Sequence

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import auth
from app.db import initialize_db


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Manage framework API keys")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create", help="create a key and print it once")
    create.add_argument("--name", required=True, help="who or what uses the key")
    create.add_argument("--role", required=True, choices=auth.ROLES)
    sub.add_parser("list", help="list keys (never shows secrets)")
    revoke = sub.add_parser("revoke", help="revoke a key by key_id")
    revoke.add_argument("key_id")
    args = parser.parse_args(argv)

    initialize_db()
    actor = f"manage_keys:{getpass.getuser()}"
    if args.command == "create":
        try:
            key = auth.create_key(args.name, args.role, actor=actor)
        except ValueError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
        print(key)
        print("Store this key now; it cannot be shown again.", file=sys.stderr)
        return 0
    if args.command == "list":
        rows = auth.list_keys()
        print(f"{'key_id':<14}{'role':<11}{'status':<9}{'created_at':<34}name")
        for r in rows:
            status = "revoked" if r["revoked_at"] else "active"
            print(f"{r['key_id']:<14}{r['role']:<11}{status:<9}{r['created_at']:<34}{r['name']}")
        return 0
    if auth.revoke_key(args.key_id, actor=actor):
        print(f"revoked {args.key_id}")
        return 0
    print(f"error: no active key with key_id {args.key_id}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())

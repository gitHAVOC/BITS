"""API-key authentication, roles and the request actor.

Keys look like ``bits_<key_id>_<secret>``. Only ``key_id`` (public, for lookup), a random
per-key salt and ``sha256(salt + secret)`` are stored. SHA-256 with a salt is acceptable
for high-entropy random keys in this prototype; a production system would use a slow KDF
(argon2id or bcrypt) and a secrets manager (docs/DECISIONS.md D-027).

Roles: ``submitter`` (changes, validations, pipelines, experiment runs), ``approver``
(approvals), ``admin`` (everything, including overrides, exports and key management).
Every authenticated role may read.

``AUTH_ENABLED`` defaults to true. Setting it to false is the explicit development profile:
requests are then attributed to the actor ``dev-unauthenticated`` with admin rights.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, Header, HTTPException, Request

from app.context import current_actor
from app.db import audit_event, now, reader, transaction

ROLES = ("submitter", "approver", "admin")
KEY_PREFIX = "bits"
DEV_ACTOR = "dev-unauthenticated"


@dataclass(frozen=True)
class Principal:
    name: str
    role: str
    key_id: Optional[str] = None


def auth_enabled() -> bool:
    return os.environ.get("AUTH_ENABLED", "true").strip().lower() not in ("0", "false", "no", "off")


def _hash(secret: str, salt: str) -> str:
    return hashlib.sha256((salt + secret).encode("utf-8")).hexdigest()


def create_key(name: str, role: str, actor: str = "manage_keys") -> str:
    """Create a key and return it in full. It is shown once and never stored in clear."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {', '.join(ROLES)}")
    if not name.strip() or len(name) > 100:
        raise ValueError("name must be 1 to 100 characters")
    key_id, secret, salt = secrets.token_hex(6), secrets.token_urlsafe(32), secrets.token_hex(16)
    with transaction() as db:
        db.execute(
            "INSERT INTO api_keys (key_id, name, role, salt, key_hash, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (key_id, name.strip(), role, salt, _hash(secret, salt), now()),
        )
        audit_event(
            db, None, "API_KEY_CREATED", f"key_id={key_id}; name={name}; role={role}", actor=actor
        )
    return f"{KEY_PREFIX}_{key_id}_{secret}"


def list_keys() -> List[Dict[str, Any]]:
    with reader() as db:
        rows = db.execute(
            "SELECT key_id, name, role, created_at, revoked_at FROM api_keys ORDER BY id"
        ).fetchall()
    return [dict(r) for r in rows]


def revoke_key(key_id: str, actor: str = "manage_keys") -> bool:
    with transaction() as db:
        cursor = db.execute(
            "UPDATE api_keys SET revoked_at = ? WHERE key_id = ? AND revoked_at IS NULL",
            (now(), key_id),
        )
        if cursor.rowcount:
            audit_event(db, None, "API_KEY_REVOKED", f"key_id={key_id}", actor=actor)
        return bool(cursor.rowcount)


def authenticate(raw_key: str) -> Optional[Principal]:
    parts = raw_key.strip().split("_", 2)
    if len(parts) != 3 or parts[0] != KEY_PREFIX:
        return None
    _, key_id, secret = parts
    # Hosted role credentials are independently generated 192-bit random tokens.
    # Only their role-bound digests are provisioned on the API service.
    if key_id in ROLES:
        digest = os.getenv(f"BITS_{key_id.upper()}_SHA256", "")
        if not digest or not hmac.compare_digest(_hash(secret, key_id), digest):
            return None
        return Principal(name=key_id, role=key_id, key_id=key_id)
    with reader() as db:
        row = db.execute(
            "SELECT name, role, salt, key_hash, revoked_at FROM api_keys WHERE key_id = ?",
            (key_id,),
        ).fetchone()
    if row is None or row["revoked_at"] is not None:
        return None
    if not hmac.compare_digest(_hash(secret, row["salt"]), row["key_hash"]):
        return None
    return Principal(row["name"], row["role"], key_id)


async def get_principal(
    request: Request, x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")
) -> Principal:
    # async on purpose: the ContextVar set here is copied into the threadpool that runs the
    # (sync) route, so audit_event() can attribute writes to the caller.
    if not auth_enabled():
        principal = Principal(DEV_ACTOR, "admin")
    else:
        if not x_api_key:
            raise HTTPException(
                status_code=401,
                detail="Missing X-API-Key header",
                headers={"WWW-Authenticate": "ApiKey"},
            )
        found = authenticate(x_api_key)
        if found is None:
            raise HTTPException(
                status_code=401,
                detail="Invalid or revoked API key",
                headers={"WWW-Authenticate": "ApiKey"},
            )
        principal = found
    current_actor.set(principal.name)
    request.state.principal = principal
    return principal


def require(*roles: str, write: bool = False) -> Callable[..., Any]:
    """Dependency: the caller must hold one of ``roles`` (admin always passes)."""
    from app.ratelimit import enforce_rate_limit

    async def dependency(
        request: Request, principal: Principal = Depends(get_principal)
    ) -> Principal:
        if roles and principal.role != "admin" and principal.role not in roles:
            raise HTTPException(
                status_code=403,
                detail=f"role '{principal.role}' may not do this (needs {' or '.join(roles)})",
            )
        if write:
            enforce_rate_limit(principal.key_id or (request.client.host if request.client else "?"))
        return principal

    return dependency


reader_role = require()  # any authenticated role

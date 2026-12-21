"""Request-scoped context shared by the auth layer and the audit writer."""

from __future__ import annotations

from contextvars import ContextVar

# Name of the authenticated caller; audit_event() records it as the actor.
current_actor: ContextVar[str] = ContextVar("current_actor", default="system")

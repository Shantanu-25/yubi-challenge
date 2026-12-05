"""Append-only audit logging service."""

from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from models.audit import AuditLog


def record_audit_event(
    db: Session,
    *,
    simulation_run_id: Optional[UUID],
    client_id: Optional[UUID],
    entity_type: str,
    entity_id: str,
    action: str,
    actor: str,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit log entry inside the caller's DB session."""
    entry = AuditLog(
        simulation_run_id=simulation_run_id,
        client_id=client_id,
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        actor=actor,
        details=details or {},
    )
    db.add(entry)
    return entry

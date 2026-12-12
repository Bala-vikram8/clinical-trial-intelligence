from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.telemetry import metrics_registry
from app.db.models import AuditEvent


class AuditPersistenceError(RuntimeError):
    """Raised when immutable audit logging fails; callers must fail closed."""


GENESIS_HASH = "0" * 64


def _format_ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="microseconds")


def _compute_event_hash(
    previous_hash: str,
    event_type: str,
    actor_subject: str,
    actor_role: str,
    resource_type: str,
    resource_id: str,
    outcome: str,
    details: dict[str, Any],
    created_at_iso: str,
) -> str:
    canonical = json.dumps(
        {
            "previous_hash": previous_hash,
            "event_type": event_type,
            "actor_subject": actor_subject,
            "actor_role": actor_role,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "outcome": outcome,
            "details": details,
            "created_at": created_at_iso,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def record_audit_event(
    db: Session,
    *,
    event_type: str,
    actor_subject: str,
    actor_role: str,
    resource_type: str,
    resource_id: str,
    outcome: str,
    details: dict[str, Any] | None = None,
    http_method: str | None = None,
    http_path: str | None = None,
    status_code: int | None = None,
) -> AuditEvent:
    """Append a hash-chained immutable audit record inside the caller transaction.

    Raises AuditPersistenceError if audit persistence fails so the transaction rolls back
    and the request fails closed.
    """
    settings = get_settings()
    if settings.simulate_audit_db_failure:
        metrics_registry.record_error("audit_persistence_failure")
        raise AuditPersistenceError("Simulated database failure during audit persistence.")

    payload = details or {}
    now = datetime.now(UTC)
    try:
        bind = db.get_bind()
        if bind is not None and bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(998877)"))

        last_event = db.execute(
            select(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(1)
        ).scalar_one_or_none()
        if last_event is not None:
            prev_dt = last_event.created_at
            if prev_dt.tzinfo is None:
                prev_dt = prev_dt.replace(tzinfo=UTC)
            if now <= prev_dt:
                now = prev_dt + timedelta(microseconds=1)
        prev_hash = last_event.event_hash if last_event else GENESIS_HASH
        event_hash = _compute_event_hash(
            previous_hash=prev_hash,
            event_type=event_type,
            actor_subject=actor_subject,
            actor_role=actor_role,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            details=payload,
            created_at_iso=_format_ts(now),
        )
        event = AuditEvent(
            event_type=event_type,
            actor_subject=actor_subject,
            actor_role=actor_role,
            resource_type=resource_type,
            resource_id=resource_id,
            http_method=http_method,
            http_path=http_path,
            status_code=status_code,
            outcome=outcome,
            details=payload,
            previous_hash=prev_hash,
            event_hash=event_hash,
            created_at=now,
        )
        db.add(event)
        db.flush()
        return event
    except AuditPersistenceError:
        raise
    except Exception as exc:
        metrics_registry.record_error("audit_persistence_failure")
        raise AuditPersistenceError(f"Failed to persist audit record: {exc}") from exc


def verify_audit_chain(db: Session) -> tuple[bool, int]:
    events = db.execute(select(AuditEvent).order_by(AuditEvent.created_at.asc())).scalars().all()
    prev = GENESIS_HASH
    for ev in events:
        if ev.previous_hash != prev:
            return False, len(events)
        dt = ev.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        expected = _compute_event_hash(
            previous_hash=ev.previous_hash,
            event_type=ev.event_type,
            actor_subject=ev.actor_subject,
            actor_role=ev.actor_role,
            resource_type=ev.resource_type,
            resource_id=ev.resource_id,
            outcome=ev.outcome,
            details=ev.details or {},
            created_at_iso=_format_ts(dt),
        )
        if ev.event_hash != expected:
            return False, len(events)
        prev = ev.event_hash
    return True, len(events)

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.telemetry import metrics_registry
from app.db.models import AuditEvent


class AuditPersistenceError(RuntimeError):
    """Raised when tamper-evident audit logging fails; callers must fail closed."""


GENESIS_HASH = "0" * 64

TAMPER_EVIDENT_STORAGE_MODEL = "tamper_evident_append_only_postgres"
WORM_IMMUTABILITY_NOTE = (
    "PostgreSQL hash-chained records with BEFORE UPDATE/DELETE triggers provide tamper-evident "
    "append-only integrity within the application database, not genuine WORM immutability. "
    "For regulatory-grade WORM immutability, replicate signed audit logs to external WORM storage "
    "(e.g., Azure Immutable Blob Storage with time-based retention or legal hold)."
)


@dataclass(frozen=True)
class AuditVerificationResult:
    chain_valid: bool
    event_count: int
    storage_model: str
    db_append_only_trigger_active: bool
    first_invalid_sequence: int | None
    integrity_scope_note: str


def _format_ts(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="microseconds")


def _compute_event_hash_v1(
    *,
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


def _compute_event_hash_v2(
    *,
    sequence_number: int,
    previous_hash: str,
    event_type: str,
    actor_subject: str,
    actor_role: str,
    resource_type: str,
    resource_id: str,
    http_method: str | None,
    http_path: str | None,
    status_code: int | None,
    outcome: str,
    details: dict[str, Any],
    created_at_iso: str,
    hmac_secret: str = "",
) -> str:
    canonical = json.dumps(
        {
            "sequence_number": sequence_number,
            "previous_hash": previous_hash,
            "event_type": event_type,
            "actor_subject": actor_subject,
            "actor_role": actor_role,
            "resource_type": resource_type,
            "resource_id": resource_id,
            "http_method": http_method,
            "http_path": http_path,
            "status_code": status_code,
            "outcome": outcome,
            "details": details,
            "created_at": created_at_iso,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    if hmac_secret:
        return hmac.new(hmac_secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return hashlib.sha256(canonical).hexdigest()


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
    """Append a hash-chained tamper-evident audit record inside the caller transaction.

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
            select(AuditEvent).order_by(AuditEvent.sequence_number.desc()).limit(1)
        ).scalar_one_or_none()
        if last_event is not None:
            prev_dt = last_event.created_at
            if prev_dt.tzinfo is None:
                prev_dt = prev_dt.replace(tzinfo=UTC)
            if now <= prev_dt:
                now = prev_dt + timedelta(microseconds=1)
            next_seq = int(last_event.sequence_number) + 1
            prev_hash = last_event.event_hash
        else:
            next_seq = 1
            prev_hash = GENESIS_HASH

        hmac_secret = settings.audit_hmac_secret.strip()
        hash_ver = 3 if hmac_secret else 2
        event_hash = _compute_event_hash_v2(
            sequence_number=next_seq,
            previous_hash=prev_hash,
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
            created_at_iso=_format_ts(now),
            hmac_secret=hmac_secret,
        )
        event = AuditEvent(
            sequence_number=next_seq,
            hash_version=hash_ver,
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


def check_append_only_trigger(db: Session) -> bool:
    try:
        bind = db.get_bind()
        if bind is None or bind.dialect.name != "postgresql":
            return False
        row = db.execute(
            text(
                "SELECT 1 FROM pg_trigger "
                "WHERE tgname = 'trg_audit_events_append_only' "
                "AND tgrelid = 'audit_events'::regclass "
                "AND NOT tgisinternal"
            )
        ).first()
        return row is not None
    except Exception:
        return False


def verify_audit_chain_detailed(db: Session) -> AuditVerificationResult:
    settings = get_settings()
    hmac_secret = settings.audit_hmac_secret.strip()
    events = db.execute(select(AuditEvent).order_by(AuditEvent.sequence_number.asc())).scalars().all()
    trigger_active = check_append_only_trigger(db)

    prev = GENESIS_HASH
    expected_seq = 1
    for ev in events:
        if int(ev.sequence_number) != expected_seq:
            return AuditVerificationResult(
                chain_valid=False,
                event_count=len(events),
                storage_model=TAMPER_EVIDENT_STORAGE_MODEL,
                db_append_only_trigger_active=trigger_active,
                first_invalid_sequence=expected_seq,
                integrity_scope_note=WORM_IMMUTABILITY_NOTE,
            )
        if ev.previous_hash != prev:
            return AuditVerificationResult(
                chain_valid=False,
                event_count=len(events),
                storage_model=TAMPER_EVIDENT_STORAGE_MODEL,
                db_append_only_trigger_active=trigger_active,
                first_invalid_sequence=int(ev.sequence_number),
                integrity_scope_note=WORM_IMMUTABILITY_NOTE,
            )
        dt = ev.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)

        if int(ev.hash_version) == 1:
            expected = _compute_event_hash_v1(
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
        else:
            secret_for_row = hmac_secret if int(ev.hash_version) == 3 else ""
            expected = _compute_event_hash_v2(
                sequence_number=int(ev.sequence_number),
                previous_hash=ev.previous_hash,
                event_type=ev.event_type,
                actor_subject=ev.actor_subject,
                actor_role=ev.actor_role,
                resource_type=ev.resource_type,
                resource_id=ev.resource_id,
                http_method=ev.http_method,
                http_path=ev.http_path,
                status_code=ev.status_code,
                outcome=ev.outcome,
                details=ev.details or {},
                created_at_iso=_format_ts(dt),
                hmac_secret=secret_for_row,
            )

        if ev.event_hash != expected:
            return AuditVerificationResult(
                chain_valid=False,
                event_count=len(events),
                storage_model=TAMPER_EVIDENT_STORAGE_MODEL,
                db_append_only_trigger_active=trigger_active,
                first_invalid_sequence=int(ev.sequence_number),
                integrity_scope_note=WORM_IMMUTABILITY_NOTE,
            )
        prev = ev.event_hash
        expected_seq += 1

    return AuditVerificationResult(
        chain_valid=True,
        event_count=len(events),
        storage_model=TAMPER_EVIDENT_STORAGE_MODEL,
        db_append_only_trigger_active=trigger_active,
        first_invalid_sequence=None,
        integrity_scope_note=WORM_IMMUTABILITY_NOTE,
    )


def verify_audit_chain(db: Session) -> tuple[bool, int]:
    res = verify_audit_chain_detailed(db)
    return res.chain_valid, res.event_count

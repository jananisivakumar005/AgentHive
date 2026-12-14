"""Security audit trail writer."""

from __future__ import annotations

import uuid
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.db.models import AuditLog
from agenthive.logging_config import get_logger, redact_processor

log = get_logger(__name__)


async def record_audit(
    session: AsyncSession,
    *,
    action: str,
    outcome: str,
    actor_user_id: uuid.UUID | None = None,
    target: str | None = None,
    ip: str | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """Add an audit row to the current unit of work (caller commits)."""
    ctx = structlog.contextvars.get_contextvars()
    safe_detail = dict(redact_processor(None, "", dict(detail or {})))
    session.add(
        AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            outcome=outcome,
            target=target,
            ip=ip,
            correlation_id=ctx.get("correlation_id"),
            detail=safe_detail,
        )
    )
    log.info("audit", action=action, outcome=outcome, target=target)

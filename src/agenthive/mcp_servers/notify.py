"""Notification MCP server: approvals and outbound notifications.

External channels (email, webhook) are only sent when ALL of these hold,
checked here independently of the worker:
* the token carries the approval id (``apr`` claim) and it matches the request,
* the approval row is ``approved``, unexpired, and belongs to the token's execution,
* the payload digest matches what the human approved (no swapped content).

Email uses SMTP when ``SMTP_HOST`` is configured; otherwise it is written to a
local outbox directory and the result says ``status: "outbox"`` — it is never
reported as sent.

    python -m agenthive.mcp_servers.notify
"""

from __future__ import annotations

import asyncio
import smtplib
import uuid
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Annotated, Any, Literal

import sqlalchemy as sa
from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agenthive.config import Settings, get_settings
from agenthive.db.models import Approval, Notification
from agenthive.db.session import create_engine, create_sessionmaker
from agenthive.domain.enums import ApprovalStatus
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.mcp_servers.common import Envelope, ToolInputError, build_server, runtime, serve
from agenthive.security.url_guard import URLBlockedError, check_url, safe_client

Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
IdemKey = Annotated[str, Field(min_length=8, max_length=128)]


def create_server(settings: Settings) -> MCPServer:
    server = build_server("notify", settings, "Approvals and notifications.")
    rt = runtime("notify", settings)
    engine = create_engine(settings)
    sm = create_sessionmaker(engine)

    async def _send_email(recipient: str, subject: str, body: str) -> str:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, recipient, subject
        msg.set_content(body)
        if settings.smtp_host:

            def _smtp() -> None:
                with smtplib.SMTP(settings.smtp_host or "", settings.smtp_port, timeout=15) as s:
                    s.starttls()
                    if settings.smtp_user and settings.smtp_password:
                        s.login(settings.smtp_user, settings.smtp_password.get_secret_value())
                    s.send_message(msg)

            await asyncio.to_thread(_smtp)
            return "sent"
        out = settings.notification_outbox.resolve()
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{uuid.uuid4().hex}.eml").write_bytes(bytes(msg))
        return "outbox"

    async def _send_webhook(url: str, subject: str, body: str) -> str:
        try:
            check_url(url, allow_http=False)
        except URLBlockedError as exc:
            raise AppError(ErrorCode.FORBIDDEN, f"webhook blocked: {exc}") from exc
        async with safe_client() as client:
            r = await client.post(url, json={"subject": subject, "body": body})
        if r.status_code >= 400:
            raise AppError(ErrorCode.UNAVAILABLE, f"webhook returned {r.status_code}")
        return "sent"

    @server.tool()
    async def create_notification(
        channel: Literal["inapp", "email", "webhook"],
        recipient: Annotated[str, Field(min_length=3, max_length=320)],
        subject: Annotated[str, Field(min_length=1, max_length=200)],
        body: Annotated[str, Field(max_length=50_000)],
        idempotency_key: IdemKey,
        approval_id: str | None = None,
        payload_digest: Digest | None = None,
    ) -> Envelope:
        """Send a notification. External channels require an approved human approval."""

        async def run(c: Any) -> Any:
            async with sm() as s:
                existing = await s.scalar(
                    sa.select(Notification).where(Notification.idempotency_key == idempotency_key)
                )
                if existing is not None:  # retried call: never send twice
                    return {
                        "notification_id": str(existing.id),
                        "status": existing.status,
                        "duplicate": True,
                    }
                apr_uuid: uuid.UUID | None = None
                if channel != "inapp":
                    if not approval_id or approval_id != c.approval_id:
                        raise AppError(
                            ErrorCode.FORBIDDEN,
                            "external notifications require an approval bound to this token",
                        )
                    apr_uuid = uuid.UUID(approval_id)
                    approval = await s.get(Approval, apr_uuid)
                    now = datetime.now(UTC)
                    if (
                        approval is None
                        or str(approval.execution_id) != c.execution_id
                        or approval.status is not ApprovalStatus.APPROVED
                        or approval.expires_at <= now
                    ):
                        raise AppError(
                            ErrorCode.FORBIDDEN,
                            "approval missing, not approved, expired, or for another execution",
                        )
                    if payload_digest != approval.payload_digest:
                        raise AppError(
                            ErrorCode.FORBIDDEN, "payload differs from what was approved"
                        )
                if channel == "email":
                    status = await _send_email(recipient, subject, body)
                elif channel == "webhook":
                    status = await _send_webhook(recipient, subject, body)
                else:
                    status = "sent"
                row = Notification(
                    execution_id=uuid.UUID(c.execution_id),
                    approval_id=apr_uuid,
                    channel=channel,
                    recipient=recipient,
                    subject=subject,
                    status=status,
                    idempotency_key=idempotency_key,
                )
                s.add(row)
                await s.commit()
                return {"notification_id": str(row.id), "status": status, "duplicate": False}

        return await rt.run("create_notification", "notify.send", run)

    @server.tool()
    async def request_human_approval(
        action: Annotated[str, Field(min_length=3, max_length=64)],
        justification: Annotated[str, Field(min_length=3, max_length=2000)],
        payload_digest: Digest,
        idempotency_key: IdemKey,
        expires_in_hours: Annotated[int, Field(ge=1, le=72)] = 24,
    ) -> Envelope:
        """Create (idempotently) a pending approval for this execution."""

        async def run(c: Any) -> Any:
            async with sm() as s:
                row = await s.scalar(
                    sa.select(Approval).where(Approval.idempotency_key == idempotency_key)
                )
                if row is None:
                    row = Approval(
                        execution_id=uuid.UUID(c.execution_id),
                        action=action,
                        justification=justification,
                        payload_digest=payload_digest,
                        idempotency_key=idempotency_key,
                        expires_at=datetime.now(UTC) + timedelta(hours=expires_in_hours),
                    )
                    s.add(row)
                    await s.commit()
                elif str(row.execution_id) != c.execution_id:
                    raise ToolInputError("idempotency key belongs to another execution")
                return {"approval_id": str(row.id), "status": row.status.value}

        return await rt.run("request_human_approval", "approval.request", run)

    @server.tool()
    async def retrieve_approval_status(
        approval_id: Annotated[str, Field(min_length=36, max_length=36)],
    ) -> Envelope:
        """Status of an approval belonging to this execution."""

        async def run(c: Any) -> Any:
            async with sm() as s:
                row = await s.get(Approval, uuid.UUID(approval_id))
                if row is None or str(row.execution_id) != c.execution_id:
                    raise ToolInputError("approval not found", code="NOT_FOUND")
                return {
                    "approval_id": approval_id,
                    "status": row.status.value,
                    "expires_at": row.expires_at.isoformat(),
                }

        return await rt.run("retrieve_approval_status", "approval.request", run)

    return server


if __name__ == "__main__":
    serve("notify", create_server, get_settings())

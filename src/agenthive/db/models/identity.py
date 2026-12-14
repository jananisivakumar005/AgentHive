"""Identity, auth, files, memory metadata and feedback tables."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import CITEXT, INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from agenthive.db.base import Base, CreatedAt, UUIDPk, enum_column
from agenthive.domain.enums import MemoryKind, Role


class User(UUIDPk, CreatedAt, Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(CITEXT, unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(sa.Text, nullable=False)
    role: Mapped[Role] = mapped_column(enum_column(Role, name="role"), nullable=False)
    active: Mapped[bool] = mapped_column(sa.Boolean, nullable=False, server_default=sa.true())
    # Per-user cost quota (USD/day); enforced from Phase 5.
    daily_cost_limit_usd: Mapped[float] = mapped_column(
        sa.Numeric(10, 4), nullable=False, server_default="5.0"
    )
    updated_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True),
        server_default=sa.func.now(),
        onupdate=sa.func.now(),
        nullable=False,
    )


class RefreshToken(UUIDPk, CreatedAt, Base):
    """Opaque refresh tokens, stored only as SHA-256 hashes.

    ``family_id`` groups a chain of rotated tokens. Presenting an already-rotated
    token (reuse) revokes the whole family: a classic stolen-token signal.
    """

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(sa.String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(sa.DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    replaced_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    user_agent: Mapped[str | None] = mapped_column(sa.String(256))
    ip: Mapped[str | None] = mapped_column(INET)


class AuditLog(UUIDPk, CreatedAt, Base):
    """Append-only security audit trail (logins, role changes, deletions, approvals)."""

    __tablename__ = "audit_log"

    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    action: Mapped[str] = mapped_column(sa.String(64), nullable=False, index=True)
    target: Mapped[str | None] = mapped_column(sa.String(128))
    outcome: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    ip: Mapped[str | None] = mapped_column(INET)
    correlation_id: Mapped[str | None] = mapped_column(sa.String(64))
    detail: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class UploadedFile(UUIDPk, CreatedAt, Base):
    __tablename__ = "uploaded_files"
    __table_args__ = (sa.UniqueConstraint("user_id", "sha256"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    filename: Mapped[str] = mapped_column(sa.String(255), nullable=False)
    mime: Mapped[str] = mapped_column(sa.String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(sa.BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(sa.Text, nullable=False)


class SessionMessage(UUIDPk, CreatedAt, Base):
    """Short-term memory: recent objectives/summaries in a session (24h TTL)."""

    __tablename__ = "session_messages"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    role: Mapped[str] = mapped_column(sa.String(16), nullable=False)
    content: Mapped[str] = mapped_column(sa.Text, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(
        sa.DateTime(timezone=True), nullable=False, index=True
    )


class MemoryItem(UUIDPk, CreatedAt, Base):
    """Long-term / semantic memory metadata. Vectors live in Qdrant."""

    __tablename__ = "memory_items"
    __table_args__ = (sa.UniqueConstraint("user_id", "content_hash"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        sa.ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    kind: Mapped[MemoryKind] = mapped_column(
        enum_column(MemoryKind, name="memory_kind"), nullable=False
    )
    content_hash: Mapped[str] = mapped_column(sa.String(64), nullable=False)
    qdrant_point_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    source_execution_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("executions.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True), index=True)


class Feedback(UUIDPk, CreatedAt, Base):
    __tablename__ = "feedback"
    __table_args__ = (
        sa.UniqueConstraint("execution_id", "user_id"),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name="rating_range"),
    )

    execution_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("executions.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    rating: Mapped[int] = mapped_column(sa.SmallInteger, nullable=False)
    labels: Mapped[list[str]] = mapped_column(JSONB, nullable=False, server_default="[]")
    comment: Mapped[str | None] = mapped_column(sa.String(2000))

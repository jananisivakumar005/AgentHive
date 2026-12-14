"""Domain enumerations shared across API, worker and persistence.

Stored in PostgreSQL as VARCHAR + CHECK constraint (not native ENUM types),
which keeps Alembic migrations simple when values are added.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    VIEWER = "viewer"
    ANALYST = "analyst"
    ADMIN = "admin"


class TaskCategory(StrEnum):
    BUSINESS_ANALYTICS = "business_analytics"
    RESEARCH = "research"
    DOCUMENT_ANALYSIS = "document_analysis"
    DATA_PROCESSING = "data_processing"
    MIXED = "mixed"


class Complexity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class ExecutionStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_APPROVAL = "awaiting_approval"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    SUCCEEDED = "succeeded"
    PARTIAL = "partial"
    FAILED = "failed"


class SubtaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    NEEDS_REVISION = "needs_revision"
    AWAITING_APPROVAL = "awaiting_approval"
    SUCCEEDED = "succeeded"
    SKIPPED = "skipped"
    FAILED = "failed"


class AgentName(StrEnum):
    SUPERVISOR = "supervisor"
    RESEARCH = "research"
    DATA_ANALYST = "data_analyst"
    DATABASE = "database"
    CRITIC = "critic"
    REPORT = "report"


class RunStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    NEEDS_APPROVAL = "needs_approval"


class ToolCallStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REJECTED = "rejected"
    TIMEOUT = "timeout"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    DENIED = "denied"
    EXPIRED = "expired"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


class JobKind(StrEnum):
    RUN = "run"
    RESUME = "resume"


class GuardrailLayer(StrEnum):
    INPUT = "input"
    AGENT = "agent"
    TOOL = "tool"
    OUTPUT = "output"
    HITL = "hitl"


class GuardrailAction(StrEnum):
    ALLOW = "allow"
    WARN = "warn"
    REDACT = "redact"
    BLOCK = "block"


class EvidenceKind(StrEnum):
    SQL_RESULT = "sql_result"
    DATASET = "dataset"
    STATISTIC = "statistic"
    DOCUMENT_TEXT = "document_text"
    WEB_PAGE = "web_page"
    SEARCH_RESULT = "search_result"
    CHART = "chart"


class MemoryKind(StrEnum):
    PREFERENCE = "preference"
    EXECUTION_SUMMARY = "execution_summary"
    DOCUMENT_CHUNK = "document_chunk"

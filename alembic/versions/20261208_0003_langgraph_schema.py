"""langgraph checkpoint schema

The LangGraph Postgres checkpointer manages its own tables (``saver.setup()``).
They live in a dedicated ``langgraph`` schema so they never mix with
application tables and Alembic's model-drift check ignores them.

Revision ID: 0003_langgraph_schema
Revises: 0002_exec_options
Create Date: 2026-12-08
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_langgraph_schema"
down_revision: str | None = "0002_exec_options"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS langgraph")


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS langgraph CASCADE")

"""Database MCP server: schema inspection and validated read-only SQL.

Holds the ONLY business-DB credentials in the system (``BIZDATA_URL``, the
``bizdata_reader`` role). Three independent layers protect the data:
1. ``sql_guard`` AST validation + table allowlist (this process),
2. ``BEGIN READ ONLY`` + ``SET LOCAL statement_timeout`` per query,
3. the role's grants (SELECT on sales/marketing only) and server-side settings.

    python -m agenthive.mcp_servers.database
"""

from __future__ import annotations

import datetime as dt
import decimal
import json
import uuid
from typing import Annotated, Any

import asyncpg
from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agenthive.config import Settings, get_settings
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.mcp_servers.common import (
    Envelope,
    ToolInputError,
    build_server,
    runtime,
    serve,
)
from agenthive.security.sql_guard import SQLRejectedError, validate_sql

MAX_RESULT_BYTES = 512 * 1024
_TABLE = r"^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$"


def _jsonable(v: Any) -> Any:
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dt.datetime | dt.date | dt.time):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, bytes | memoryview):
        return "<binary>"
    return v


class BizDB:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.allowed = frozenset(s.lower() for s in settings.bizdata_allowed_schemas)
        self._pool: asyncpg.Pool | None = None

    async def pool(self) -> asyncpg.Pool:
        if self._pool is None:
            if self.settings.bizdata_url is None:
                raise AppError(ErrorCode.UNAVAILABLE, "business database not configured")
            dsn = self.settings.bizdata_url.get_secret_value().replace(
                "postgresql+asyncpg://", "postgresql://", 1
            )
            self._pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5, command_timeout=30)
        return self._pool

    async def fetch(
        self, sql: str, *args: Any, timeout_ms: int | None = None
    ) -> list[asyncpg.Record]:
        pool = await self.pool()
        timeout = timeout_ms or self.settings.bizdata_statement_timeout_ms
        try:
            async with pool.acquire() as conn, conn.transaction(readonly=True):
                await conn.execute(f"SET LOCAL statement_timeout = {int(timeout)}")
                return list(await conn.fetch(sql, *args))
        except asyncpg.QueryCanceledError as exc:
            raise AppError(ErrorCode.TIMEOUT, f"query exceeded {timeout} ms") from exc
        except asyncpg.InsufficientPrivilegeError as exc:
            raise AppError(ErrorCode.FORBIDDEN, "permission denied by the database") from exc
        except (
            asyncpg.PostgresSyntaxError,
            asyncpg.UndefinedTableError,
            asyncpg.UndefinedColumnError,
            asyncpg.UndefinedFunctionError,
            asyncpg.DataError,
            asyncpg.GroupingError,
        ) as exc:
            raise ToolInputError(
                f"database error: {str(exc).splitlines()[0][:300]}", code="SQL_ERROR"
            ) from exc
        except (OSError, asyncpg.PostgresConnectionError) as exc:
            raise AppError(ErrorCode.UNAVAILABLE, "database unavailable") from exc

    async def tables(self) -> list[dict[str, Any]]:
        rows = await self.fetch(
            """
            SELECT t.table_schema, t.table_name,
                   obj_description(format('%I.%I', t.table_schema, t.table_name)::regclass)
                       AS comment,
                   (SELECT reltuples::bigint FROM pg_class
                     WHERE oid = format('%I.%I', t.table_schema, t.table_name)::regclass)
                       AS row_estimate
            FROM information_schema.tables t
            WHERE t.table_schema = ANY($1::text[]) AND t.table_type = 'BASE TABLE'
            ORDER BY 1, 2""",
            sorted(self.allowed),
        )
        return [
            {
                "table": f"{r['table_schema']}.{r['table_name']}",
                "comment": r["comment"],
                "row_estimate": max(int(r["row_estimate"] or 0), 0),
            }
            for r in rows
        ]

    async def describe(self, table: str) -> dict[str, Any]:
        schema, name = table.split(".", 1)
        if schema not in self.allowed:
            raise AppError(ErrorCode.FORBIDDEN, f"schema '{schema}' is not accessible")
        cols = await self.fetch(
            """
            SELECT column_name, data_type, is_nullable FROM information_schema.columns
            WHERE table_schema = $1 AND table_name = $2 ORDER BY ordinal_position""",
            schema,
            name,
        )
        if not cols:
            raise ToolInputError(f"table {table} not found", code="NOT_FOUND")
        fks = await self.fetch(
            """
            SELECT kcu.column_name, ccu.table_schema || '.' || ccu.table_name AS ref_table,
                   ccu.column_name AS ref_column
            FROM information_schema.table_constraints tc
            JOIN information_schema.key_column_usage kcu
              ON tc.constraint_name = kcu.constraint_name AND tc.table_schema = kcu.table_schema
            JOIN information_schema.constraint_column_usage ccu
              ON ccu.constraint_name = tc.constraint_name
            WHERE tc.constraint_type = 'FOREIGN KEY' AND tc.table_schema = $1
              AND tc.table_name = $2""",
            schema,
            name,
        )
        return {
            "table": table,
            "columns": [
                {
                    "name": c["column_name"],
                    "type": c["data_type"],
                    "nullable": c["is_nullable"] == "YES",
                }
                for c in cols
            ],
            "foreign_keys": [
                {"column": f["column_name"], "references": f"{f['ref_table']}.{f['ref_column']}"}
                for f in fks
            ],
        }


def create_server(settings: Settings) -> MCPServer:
    server = build_server("database", settings, "Read-only access to the business database.")
    rt = runtime("database", settings)
    db = BizDB(settings)

    @server.tool()
    async def list_tables() -> Envelope:
        """List the business tables you may query, with descriptions and row estimates."""

        async def run(_c: Any) -> Any:
            return {"tables": await db.tables()}

        return await rt.run("list_tables", "db.schema", run)

    @server.tool()
    async def describe_table(
        table: Annotated[str, Field(pattern=_TABLE, description="schema.table, e.g. sales.orders")],
    ) -> Envelope:
        """Columns, types and foreign keys of one table."""

        async def run(_c: Any) -> Any:
            return await db.describe(table)

        return await rt.run("describe_table", "db.schema", run)

    @server.tool()
    async def inspect_schema(
        tables: Annotated[
            list[Annotated[str, Field(pattern=_TABLE)]], Field(min_length=1, max_length=10)
        ],
    ) -> Envelope:
        """Compact schema (columns + verified joins) for several tables, for writing SQL."""

        async def run(_c: Any) -> Any:
            return {"tables": [await db.describe(t) for t in tables]}

        return await rt.run("inspect_schema", "db.schema", run)

    @server.tool()
    async def execute_readonly_query(
        sql: Annotated[
            str,
            Field(
                min_length=6,
                max_length=8000,
                description="One PostgreSQL SELECT with schema-qualified "
                "tables (sales.*, marketing.*)",
            ),
        ],
        max_rows: Annotated[int, Field(ge=1, le=10000)] = 200,
    ) -> Envelope:
        """Run a validated read-only SELECT. Aggregate in SQL; results are capped."""

        async def run(_c: Any) -> Any:
            limit = min(max_rows, settings.bizdata_max_rows)
            try:
                checked = validate_sql(sql, allowed_schemas=db.allowed, max_rows=limit)
            except SQLRejectedError as exc:
                raise ToolInputError(str(exc), code="SQL_REJECTED") from exc
            rows = await db.fetch(checked.sql)
            truncated = len(rows) > limit
            rows = rows[:limit]
            columns = list(rows[0].keys()) if rows else []
            data = [{k: _jsonable(v) for k, v in r.items()} for r in rows]
            while data and len(json.dumps(data, default=str)) > MAX_RESULT_BYTES:
                data = data[: max(1, len(data) // 2)]
                truncated = True
            return {
                "columns": columns,
                "rows": data,
                "row_count": len(data),
                "truncated": truncated,
                "tables": checked.tables,
                "executed_sql": checked.sql,
            }

        return await rt.run("execute_readonly_query", "db.query", run)

    return server


if __name__ == "__main__":
    serve("database", create_server, get_settings())

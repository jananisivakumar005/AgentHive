"""Model-generated SQL validation (blueprint §14.2). Runs inside the Database MCP server.

Parse-based, not regex-based: the query is parsed into an AST with sqlglot,
validated, and then *regenerated from the AST* — the regenerated SQL is what
executes, so what we validated is exactly what runs (no comment tricks, no
second statement smuggled after a parser disagreement).

Even if this validator had a bug, the database role is read-only, cannot see
restricted schemas, and has a statement timeout (defence in depth).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import cast

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

DENIED_FUNCTIONS = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_ls_logdir",
        "pg_ls_waldir",
        "lo_import",
        "lo_export",
        "lo_get",
        "lo_put",
        "lo_from_bytea",
        "dblink",
        "dblink_exec",
        "dblink_connect",
        "set_config",
        "current_setting",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "pg_advisory_lock",
        "pg_advisory_xact_lock",
        "pg_try_advisory_lock",
        "query_to_xml",
        "query_to_json",
        "xpath",
        "pg_get_userbyid",
        "inet_server_addr",
        "inet_client_addr",
        "version",
        "pg_read_server_files",
    }
)
_FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = tuple(
    t
    for t in (
        getattr(exp, n, None)
        for n in (
            "Insert",
            "Update",
            "Delete",
            "Merge",
            "Create",
            "Drop",
            "Alter",
            "Command",
            "Copy",
            "Into",
            "Lock",
            "Set",
            "Transaction",
            "Commit",
            "Rollback",
            "Use",
            "Pragma",
            "Grant",
            "Revoke",
            "TruncateTable",
            "Analyze",
            "LoadData",
            "Describe",
        )
    )
    if isinstance(t, type)
)


class SQLRejectedError(ValueError):
    """Raised with a message that is safe to show to the agent."""


@dataclass(frozen=True, slots=True)
class ValidatedSQL:
    sql: str  # regenerated, LIMIT-wrapped SQL to execute
    tables: list[str]
    limit: int


def _func_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    if isinstance(node, exp.Func):
        return node.sql_name().lower()
    return ""


def validate_sql(  # noqa: PLR0912 - linear validation checklist
    sql: str, *, allowed_schemas: frozenset[str], max_rows: int, max_length: int = 8000
) -> ValidatedSQL:
    if not sql or not sql.strip():
        raise SQLRejectedError("empty query")
    if len(sql) > max_length:
        raise SQLRejectedError(f"query longer than {max_length} characters")
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except ParseError as exc:
        raise SQLRejectedError(f"could not parse SQL: {str(exc).splitlines()[0][:200]}") from exc
    if len(statements) != 1:
        raise SQLRejectedError("exactly one statement is allowed")
    root = statements[0]
    if not isinstance(root, exp.Select | exp.SetOperation):
        raise SQLRejectedError("only SELECT queries are allowed")

    cte_names = {c.alias_or_name.lower() for c in root.find_all(exp.CTE)}
    tables: list[str] = []
    for node in cast(Iterable[exp.Expression], root.walk()):
        if isinstance(node, _FORBIDDEN_NODES):
            raise SQLRejectedError(f"{type(node).__name__.upper()} is not allowed")
        if isinstance(node, exp.Lock):  # pragma: no cover - covered by tuple above
            raise SQLRejectedError("locking clauses are not allowed")
        name = _func_name(node)
        if name and (name in DENIED_FUNCTIONS or name.startswith(("pg_", "lo_", "dblink"))):
            raise SQLRejectedError(f"function {name}() is not allowed")
        if isinstance(node, exp.Table):
            tname = node.name.lower()
            schema = (node.db or "").lower()
            if node.catalog:
                raise SQLRejectedError("cross-database references are not allowed")
            if not schema:
                if tname in cte_names:
                    continue
                if isinstance(node.this, exp.Func | exp.Anonymous):
                    raise SQLRejectedError("table functions are not allowed")
                raise SQLRejectedError(
                    f"table '{tname}' must be schema-qualified "
                    f"(allowed schemas: {', '.join(sorted(allowed_schemas))})"
                )
            if schema not in allowed_schemas:
                raise SQLRejectedError(f"schema '{schema}' is not accessible")
            tables.append(f"{schema}.{tname}")

    inner = root.sql(dialect="postgres")
    # +1 row lets the caller detect truncation without a second query.
    wrapped = f"SELECT * FROM ({inner}) AS _q LIMIT {int(max_rows) + 1}"  # noqa: S608 - wraps AST-validated, regenerated SQL # nosec B608 - wraps AST-validated SQL
    return ValidatedSQL(sql=wrapped, tables=sorted(set(tables)), limit=max_rows)

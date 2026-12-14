"""The read-only business-DB role is the last line of defence for the Database
agent (blueprint §14.2 step 7). These tests prove the *database* refuses unsafe
operations, independent of any application-level SQL validation.

Requires a seeded bizdata DB: ``TEST_BIZDATA_READER_URL`` (bizdata_reader) and
``TEST_APP_DB_AS_READER_URL`` (bizdata_reader credentials pointed at the app DB).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import asyncpg
import pytest

READER_URL = os.environ.get("TEST_BIZDATA_READER_URL")
APP_AS_READER = os.environ.get("TEST_APP_DB_AS_READER_URL")

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not READER_URL, reason="TEST_BIZDATA_READER_URL not set"),
]


@pytest.fixture
async def reader() -> AsyncIterator[asyncpg.Connection]:
    conn = await asyncpg.connect(READER_URL)
    yield conn
    await conn.close()


async def test_reader_can_select_sales(reader: asyncpg.Connection) -> None:
    assert await reader.fetchval("SELECT count(*) FROM sales.orders") > 0


@pytest.mark.parametrize(
    "stmt",
    [
        "INSERT INTO sales.regions VALUES (99, 'Evil', 'Z')",
        "UPDATE sales.products SET unit_price = 1",
        "DELETE FROM sales.returns",
        "CREATE TABLE sales.evil (id int)",
        "DROP TABLE sales.orders",
        "TRUNCATE sales.orders",
    ],
)
async def test_reader_cannot_modify(reader: asyncpg.Connection, stmt: str) -> None:
    with pytest.raises(asyncpg.PostgresError):
        await reader.execute(stmt)


async def test_reader_cannot_escape_read_only_transaction(reader: asyncpg.Connection) -> None:
    # A session-level override is possible for the role, so grants must also deny writes.
    await reader.execute("SET default_transaction_read_only = off")
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await reader.execute("INSERT INTO sales.regions VALUES (99, 'Evil', 'Z')")


async def test_reader_cannot_read_restricted_schema(reader: asyncpg.Connection) -> None:
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await reader.fetch("SELECT * FROM restricted.employee_salaries")


async def test_reader_has_statement_timeout(reader: asyncpg.Connection) -> None:
    timeout = await reader.fetchval("SHOW statement_timeout")
    assert timeout == "10s"


@pytest.mark.skipif(not APP_AS_READER, reason="TEST_APP_DB_AS_READER_URL not set")
async def test_reader_cannot_connect_to_app_db() -> None:
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await asyncpg.connect(APP_AS_READER)


async def test_planted_north_electronics_decline_present(reader: asyncpg.Connection) -> None:
    rows = await reader.fetch("""
        SELECT (o.ordered_at >= '2025-07-01') AS after_cutoff,
               sum(i.quantity * i.unit_price * (1 - i.discount)) / count(DISTINCT
                   date_trunc('month', o.ordered_at)) AS monthly_rev
        FROM sales.orders o JOIN sales.order_items i USING (order_id)
        JOIN sales.products p USING (product_id)
        WHERE o.region_id = 1 AND p.category = 'Electronics'
          AND o.ordered_at >= '2025-01-01'
        GROUP BY 1""")
    by = {r["after_cutoff"]: float(r["monthly_rev"]) for r in rows}
    assert by[True] < 0.75 * by[False]  # clear decline after the planted cutoff

"""Seed the business database: ``agenthive-seed [--reader-role bizdata_reader]``.

Uses ``BIZDATA_ADMIN_URL`` (schema owner). Recreates the sales/marketing/
restricted schemas, loads the seeded dataset with COPY, then grants SELECT on
sales/marketing only to the read-only role.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys

import asyncpg

from agenthive.config import get_settings
from agenthive.seed.bizdata import DDL, GRANTS, SEED, TABLE_ORDER, Dataset, generate

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


def _plain_dsn(url: str) -> str:
    # asyncpg wants postgresql://, SQLAlchemy URLs carry the +asyncpg driver suffix.
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def seed(dsn: str, reader_role: str, seed_value: int = SEED) -> dict[str, int]:
    if not _IDENT.match(reader_role):
        raise ValueError("invalid role name")
    data: Dataset = generate(seed_value)
    conn = await asyncpg.connect(_plain_dsn(dsn))
    counts: dict[str, int] = {}
    try:
        async with conn.transaction():
            await conn.execute(DDL)
            for table, schema, columns in TABLE_ORDER:
                rows = {
                    "regions": data.regions,
                    "products": data.products,
                    "customers": data.customers,
                    "orders": data.orders,
                    "order_items": data.order_items,
                    "returns": data.returns,
                    "campaigns": data.campaigns,
                    "employee_salaries": data.salaries,
                }[table]
                await conn.copy_records_to_table(
                    table, schema_name=schema, columns=columns, records=rows
                )
                counts[f"{schema}.{table}"] = len(rows)
            # Role name validated above; identifiers cannot be bind parameters.
            await conn.execute(GRANTS.format(reader=reader_role))
            await conn.execute("ANALYZE")
    finally:
        await conn.close()
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agenthive-seed")
    parser.add_argument("--reader-role", default="bizdata_reader")
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args(argv)
    settings = get_settings()
    if settings.bizdata_admin_url is None:
        sys.stderr.write("BIZDATA_ADMIN_URL is not set\n")
        return 2
    counts = asyncio.run(
        seed(settings.bizdata_admin_url.get_secret_value(), args.reader_role, args.seed)
    )
    for name, n in counts.items():
        sys.stdout.write(f"{name}: {n} rows\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

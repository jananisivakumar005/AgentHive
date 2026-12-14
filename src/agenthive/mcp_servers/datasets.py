"""Dataset resolution shared by the File and Analytics MCP servers.

Agents never pass paths. A *dataset handle* is ``<file_id>`` or
``<file_id>::<sheet>``; the server resolves it via the ``uploaded_files`` table
(read-only connection), verifies the file belongs to the token's user, checks
the path is inside the storage root, and loads it with row/column caps.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import asyncpg
import pandas as pd

from agenthive.config import Settings
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.mcp_servers.common import ToolInputError

MAX_ROWS = 1_000_000
MAX_COLS = 200
_HANDLE = re.compile(r"^(?P<id>[0-9a-fA-F-]{36})(?:::(?P<sheet>[^:]{1,100}))?$")


@dataclass(frozen=True, slots=True)
class FileRecord:
    id: str
    filename: str
    mime: str
    size: int
    sha256: str
    path: Path


class FileResolver:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.root = settings.storage_root.resolve()
        self._pool: asyncpg.Pool | None = None

    async def _get_pool(self) -> asyncpg.Pool:
        if self._pool is None:
            url = self.settings.mcp_app_db_url or self.settings.database_url
            dsn = url.get_secret_value().replace("postgresql+asyncpg://", "postgresql://", 1)
            self._pool = await asyncpg.create_pool(
                dsn, min_size=1, max_size=4, server_settings={"default_transaction_read_only": "on"}
            )
        return self._pool

    async def get(self, file_id: str, user_id: str) -> FileRecord:
        try:
            fid = uuid.UUID(file_id)
        except ValueError as exc:
            raise ToolInputError("invalid file_id") from exc
        pool = await self._get_pool()
        row = await pool.fetchrow(
            "SELECT id, filename, mime, size_bytes, sha256, storage_path FROM uploaded_files "
            "WHERE id = $1 AND user_id = $2",
            fid,
            uuid.UUID(user_id),
        )
        if row is None:  # same answer for "missing" and "someone else's"
            raise ToolInputError("file not found", code="NOT_FOUND")
        path = Path(row["storage_path"]).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise AppError(ErrorCode.FORBIDDEN, "file is outside the approved storage area")
        return FileRecord(
            str(row["id"]),
            row["filename"],
            row["mime"],
            int(row["size_bytes"]),
            row["sha256"],
            path,
        )

    async def load(self, handle: str, user_id: str) -> tuple[pd.DataFrame, FileRecord, str | None]:
        m = _HANDLE.match(handle.strip())
        if not m:
            raise ToolInputError("dataset handle must be '<file_id>' or '<file_id>::<sheet>'")
        rec = await self.get(m.group("id"), user_id)
        sheet = m.group("sheet")
        return load_frame(rec, sheet), rec, sheet


def load_frame(rec: FileRecord, sheet: str | None) -> pd.DataFrame:
    if rec.path.suffix == ".csv":
        df = pd.read_csv(
            rec.path, nrows=MAX_ROWS + 1, sep=None, engine="python", on_bad_lines="skip"
        )
    elif rec.path.suffix == ".xlsx":
        # openpyxl reads cached values; formulas are never evaluated.
        df = pd.read_excel(rec.path, sheet_name=sheet or 0, nrows=MAX_ROWS + 1, engine="openpyxl")
    else:
        raise ToolInputError("not a tabular file (CSV or XLSX expected)")
    if len(df.columns) > MAX_COLS:
        raise ToolInputError(f"too many columns (> {MAX_COLS})")
    if len(df) > MAX_ROWS:
        raise ToolInputError(f"too many rows (> {MAX_ROWS})")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def schema_of(df: pd.DataFrame) -> list[dict[str, Any]]:
    out = []
    for col in df.columns:
        s = df[col]
        out.append(
            {
                "name": col,
                "dtype": str(s.dtype),
                "nulls": int(s.isna().sum()),
                "distinct": int(s.nunique(dropna=True)),
            }
        )
    return out


def records(df: pd.DataFrame, n: int) -> list[dict[str, Any]]:
    import json

    return list(json.loads(df.head(n).to_json(orient="records", date_format="iso")))

"""File uploads: type sniffing by content, size caps, content-addressed storage.

The filename is never used as a path. Files are stored at
``<storage_root>/<user_id>/<sha256>.<ext>`` and referenced everywhere by a
``file_id``; the File MCP server resolves IDs to paths itself.
"""

from __future__ import annotations

import hashlib
import io
import re
import uuid
import zipfile
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession

from agenthive.db.models import UploadedFile
from agenthive.domain.errors import AppError, ErrorCode

ALLOWED = {
    "csv": "text/csv",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
}
_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]")
MAX_ZIP_ENTRIES = 2000
MAX_UNCOMPRESSED = 200 * 1024 * 1024


def sniff(data: bytes) -> str:
    """Return 'csv' | 'xlsx' | 'pdf' from content, or raise VALIDATION."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                infos = zf.infolist()
                if (
                    len(infos) > MAX_ZIP_ENTRIES
                    or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED
                ):
                    raise AppError(ErrorCode.VALIDATION, "spreadsheet too large when unpacked")
                if "[Content_Types].xml" in zf.namelist() and b"spreadsheetml" in zf.read(
                    "[Content_Types].xml"
                ):
                    return "xlsx"
        except zipfile.BadZipFile as exc:
            raise AppError(ErrorCode.VALIDATION, "corrupt archive") from exc
        raise AppError(ErrorCode.VALIDATION, "only .xlsx archives are accepted")
    head = data[:65536]
    if b"\x00" in head:
        raise AppError(ErrorCode.VALIDATION, "unsupported binary file type")
    try:
        sample = head.decode("utf-8")
    except UnicodeDecodeError:
        try:
            sample = head.decode("latin-1")
        except UnicodeDecodeError as exc:  # pragma: no cover
            raise AppError(ErrorCode.VALIDATION, "unsupported text encoding") from exc
    lines = [ln for ln in sample.splitlines()[:20] if ln.strip()]
    if lines and all(("," in ln or ";" in ln or "\t" in ln) for ln in lines[:5]):
        return "csv"
    raise AppError(ErrorCode.VALIDATION, "file type not allowed (CSV, XLSX, PDF only)")


def safe_filename(name: str) -> str:
    base = Path(name.replace("\\", "/")).name
    return _SAFE_NAME.sub("_", base)[:200] or "upload"


async def store_upload(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    filename: str,
    data: bytes,
    root: Path,
    max_bytes: int,
) -> UploadedFile:
    if not data:
        raise AppError(ErrorCode.VALIDATION, "empty file")
    if len(data) > max_bytes:
        raise AppError(ErrorCode.PAYLOAD_TOO_LARGE, f"file exceeds {max_bytes} bytes")
    kind = sniff(data)
    digest = hashlib.sha256(data).hexdigest()
    existing = await session.scalar(
        sa.select(UploadedFile).where(
            UploadedFile.user_id == user_id, UploadedFile.sha256 == digest
        )
    )
    if existing is not None:
        return existing
    user_dir = (root / str(user_id)).resolve()
    user_dir.mkdir(parents=True, exist_ok=True)
    path = user_dir / f"{digest}.{kind}"
    path.write_bytes(data)
    row = UploadedFile(
        user_id=user_id,
        filename=safe_filename(filename),
        mime=ALLOWED[kind],
        size_bytes=len(data),
        sha256=digest,
        storage_path=str(path),
    )
    session.add(row)
    await session.commit()
    return row

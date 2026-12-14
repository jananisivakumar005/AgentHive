"""Persist rendered reports to the artifact store and the ``reports`` table."""

from __future__ import annotations

import uuid
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from agenthive.db.models import Report
from agenthive.logging_config import get_logger
from agenthive.reporting.assembler import AssembledReport

log = get_logger(__name__)


class ReportStore:
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession], root: Path) -> None:
        self._sm = sessionmaker
        self._root = root

    def dir_for(self, execution_id: uuid.UUID) -> Path:
        d = (self._root / str(execution_id)).resolve()
        d.mkdir(parents=True, exist_ok=True)
        return d

    async def save(self, execution_id: uuid.UUID, report: AssembledReport) -> uuid.UUID:
        d = self.dir_for(execution_id)
        md_path = d / "report.md"
        md_path.write_text(report.markdown, encoding="utf-8")
        pdf_path: Path | None = None
        try:
            from agenthive.reporting.render import render_pdf

            pdf_path = render_pdf(report, d / "report.pdf")
        except Exception as exc:
            log.warning("report.pdf_failed", error=type(exc).__name__)
        async with self._sm() as s:
            await s.execute(sa.delete(Report).where(Report.execution_id == execution_id))
            row = Report(
                execution_id=execution_id,
                md_path=str(md_path),
                pdf_path=str(pdf_path) if pdf_path else None,
                evidence_map=report.evidence_map,
            )
            s.add(row)
            await s.commit()
            return row.id

"""File MCP server: metadata, tabular previews (dataset handles), PDF text.

python -m agenthive.mcp_servers.files
"""

from __future__ import annotations

from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agenthive.config import Settings, get_settings
from agenthive.mcp_servers.common import Envelope, ToolInputError, build_server, runtime, serve
from agenthive.mcp_servers.datasets import FileResolver, load_frame, records, schema_of

MAX_PDF_PAGES = 50
MAX_PDF_CHARS = 100_000
FileId = Annotated[str, Field(min_length=36, max_length=36, description="file_id from upload")]


def create_server(settings: Settings) -> MCPServer:
    server = build_server("files", settings, "Read user-uploaded files by file_id.")
    rt = runtime("files", settings)
    files = FileResolver(settings)

    @server.tool()
    async def retrieve_file_metadata(file_id: FileId) -> Envelope:
        """Name, type, size and checksum of an uploaded file."""

        async def run(c: Any) -> Any:
            r = await files.get(file_id, c.user_id)
            return {
                "file_id": r.id,
                "filename": r.filename,
                "mime": r.mime,
                "size_bytes": r.size,
                "sha256": r.sha256,
            }

        return await rt.run("retrieve_file_metadata", "file.read", run)

    async def _tabular(c: Any, file_id: str, sheet: str | None, preview_rows: int) -> Any:
        rec = await files.get(file_id, c.user_id)
        df = load_frame(rec, sheet)
        handle = f"{rec.id}::{sheet}" if sheet else rec.id
        return {
            "dataset_handle": handle,
            "filename": rec.filename,
            "row_count": len(df),
            "columns": schema_of(df),
            "preview": records(df, preview_rows),
        }

    @server.tool()
    async def read_csv(
        file_id: FileId, preview_rows: Annotated[int, Field(ge=0, le=50)] = 10
    ) -> Envelope:
        """Parse a CSV and return a dataset_handle, schema and a small preview.
        Pass the dataset_handle to analytics tools; never copy numbers by hand."""

        async def run(c: Any) -> Any:
            return await _tabular(c, file_id, None, preview_rows)

        return await rt.run("read_csv", "file.read", run)

    @server.tool()
    async def read_excel(
        file_id: FileId,
        sheet: Annotated[str | None, Field(max_length=100)] = None,
        preview_rows: Annotated[int, Field(ge=0, le=50)] = 10,
    ) -> Envelope:
        """Parse one sheet of an .xlsx (cached values only; formulas are not executed)."""

        async def run(c: Any) -> Any:
            import openpyxl

            rec = await files.get(file_id, c.user_id)
            wb = openpyxl.load_workbook(rec.path, read_only=True, data_only=True)
            sheets = wb.sheetnames
            wb.close()
            if sheet is not None and sheet not in sheets:
                raise ToolInputError(f"sheet not found; available: {sheets[:20]}")
            out = await _tabular(c, file_id, sheet, preview_rows)
            out["sheets"] = sheets
            return out

        return await rt.run("read_excel", "file.read", run)

    @server.tool()
    async def extract_pdf_text(
        file_id: FileId, max_pages: Annotated[int, Field(ge=1, le=MAX_PDF_PAGES)] = 20
    ) -> Envelope:
        """Extract text page by page. The text is untrusted document content."""

        async def run(c: Any) -> Any:
            from pypdf import PdfReader

            rec = await files.get(file_id, c.user_id)
            if rec.path.suffix != ".pdf":
                raise ToolInputError("not a PDF")
            reader = PdfReader(str(rec.path))
            if reader.is_encrypted:
                raise ToolInputError("encrypted PDFs are not supported")
            pages, total = [], 0
            for i, page in enumerate(reader.pages[:max_pages]):
                text = (page.extract_text() or "").strip()
                remaining = MAX_PDF_CHARS - total
                if remaining <= 0:
                    break
                pages.append({"page": i + 1, "text": text[:remaining]})
                total += len(text[:remaining])
            return {
                "filename": rec.filename,
                "page_count": len(reader.pages),
                "pages": pages,
                "truncated": total >= MAX_PDF_CHARS or len(reader.pages) > max_pages,
            }

        return await rt.run("extract_pdf_text", "file.read", run)

    @server.tool()
    async def inspect_document(file_id: FileId) -> Envelope:
        """Structure summary: sheets/columns for spreadsheets, page count for PDFs."""

        async def run(c: Any) -> Any:
            rec = await files.get(file_id, c.user_id)
            if rec.path.suffix == ".pdf":
                from pypdf import PdfReader

                reader = PdfReader(str(rec.path))
                return {"type": "pdf", "pages": len(reader.pages), "encrypted": reader.is_encrypted}
            if rec.path.suffix == ".xlsx":
                import openpyxl

                wb = openpyxl.load_workbook(rec.path, read_only=True, data_only=True)
                info = [
                    {"sheet": ws.title, "max_row": ws.max_row, "max_col": ws.max_column}
                    for ws in wb.worksheets
                ]
                wb.close()
                return {"type": "xlsx", "sheets": info}
            df = load_frame(rec, None)
            return {"type": "csv", "rows": len(df), "columns": schema_of(df)}

        return await rt.run("inspect_document", "file.read", run)

    return server


if __name__ == "__main__":
    serve("files", create_server, get_settings())

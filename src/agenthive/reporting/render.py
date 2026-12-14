"""Markdown -> HTML -> PDF rendering (WeasyPrint).

WeasyPrint needs Pango system libraries (installed in the Docker image). If
they are missing, ``ReportStore`` logs a warning and keeps the Markdown report,
which is always the canonical artifact.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import markdown as md
from jinja2 import Environment, select_autoescape

from agenthive.reporting.assembler import AssembledReport

_TEMPLATE = """<!doctype html><html><head><meta charset="utf-8"><title>{{ title }}</title>
<style>
@page { size: A4; margin: 18mm 16mm; @bottom-right { content: counter(page) " / " counter(pages);
  font-size: 9pt; color: #666; } }
body { font-family: "DejaVu Sans", Arial, sans-serif; font-size: 11pt; line-height: 1.45;
  color: #1a1a1a; }
h1 { font-size: 20pt; margin-bottom: 2mm; } h2 { font-size: 14pt; margin-top: 8mm;
  border-bottom: 1px solid #ddd; padding-bottom: 1mm; }
table { border-collapse: collapse; width: 100%; font-size: 9pt; }
td, th { border: 1px solid #ccc; padding: 4px 6px; text-align: left; vertical-align: top; }
code { font-size: 9pt; } blockquote { border-left: 3px solid #c90; margin: 0; padding-left: 4mm;
  color: #555; } .meta { color: #666; font-size: 9pt; }
</style></head><body>
<p class="meta">AgentHive report · generated {{ generated }} · numbers resolved from recorded
evidence</p>
{{ body | safe }}
</body></html>"""

_env = Environment(autoescape=select_autoescape(default=True))


_UNSAFE_HREF = re.compile(r'(href|src)\s*=\s*"(?!https?://|#)[^"]*"', re.IGNORECASE)


def body_html(markdown_text: str) -> str:
    """Markdown -> safe HTML fragment. Raw HTML is escaped (the text came from an LLM)
    and any link/src that is not http(s) or an anchor is neutralised (javascript:, data:)."""
    html = md.markdown(
        markdown_text.replace("&", "&amp;").replace("<", "&lt;"), extensions=["tables"]
    )
    return _UNSAFE_HREF.sub(r'\1="#"', html)


def to_html(report: AssembledReport) -> str:
    body = body_html(report.markdown)
    return _env.from_string(_TEMPLATE).render(
        title=report.title, body=body, generated=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    )


def render_pdf(report: AssembledReport, out: Path) -> Path:
    from weasyprint import HTML

    # url_fetcher that refuses everything: the PDF renderer must not make network or
    # file requests on behalf of model-written content.
    def deny(url: str, *args: object, **kwargs: object) -> dict[str, object]:
        raise ValueError(f"external resource blocked: {url[:80]}")

    HTML(string=to_html(report), url_fetcher=deny).write_pdf(str(out))
    return out

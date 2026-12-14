"""Research MCP server: pluggable web search + SSRF-safe page retrieval.

Search providers are configurable (``SEARCH_PROVIDER``): ``tavily`` and
``brave`` call real APIs with your key; ``fixture`` serves recorded results and
pages from ``eval/fixtures/search`` for offline development and reproducible
evaluation. Fixture mode is labelled in every response (``provider: fixture``)
so it can never be mistaken for live web data.

    python -m agenthive.mcp_servers.research
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Annotated, Any, ClassVar

from mcp.server.mcpserver import MCPServer
from pydantic import Field

from agenthive.config import Settings, get_settings
from agenthive.domain.errors import AppError, ErrorCode
from agenthive.mcp_servers.common import Envelope, ToolInputError, build_server, runtime, serve
from agenthive.security.url_guard import URLBlockedError, check_url, safe_client, safe_get

MAX_TEXT = 20_000


class _TextExtractor(HTMLParser):
    SKIP: ClassVar[frozenset[str]] = frozenset(
        {"script", "style", "noscript", "nav", "footer", "header", "aside", "form", "svg"}
    )
    BLOCK: ClassVar[frozenset[str]] = frozenset(
        {"p", "h1", "h2", "h3", "h4", "li", "td", "th", "article", "section", "div", "br", "tr"}
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.parts: list[str] = []
        self._skip = 0
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.SKIP:
            self._skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self.SKIP and self._skip:
            self._skip -= 1
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> tuple[str, str]:
    p = _TextExtractor()
    p.feed(html)
    text = re.sub(r"[ \t]+", " ", "".join(p.parts))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return p.title.strip(), text


def main_content(text: str, min_len: int = 60) -> str:
    """Keep paragraph-like blocks; drops menus/boilerplate lines."""
    blocks = [b.strip() for b in text.split("\n") if len(b.strip()) >= min_len]
    return "\n\n".join(blocks)


class SearchBackend:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.provider = settings.search_provider

    def _fixture_dir(self) -> Path:
        return self.settings.search_fixture_path

    async def search(self, query: str, n: int) -> list[dict[str, Any]]:
        if self.provider == "fixture":
            return self._fixture_search(query, n)
        if self.settings.search_api_key is None:
            raise AppError(ErrorCode.UNAVAILABLE, f"{self.provider} search needs SEARCH_API_KEY")
        key = self.settings.search_api_key.get_secret_value()
        import httpx

        async with httpx.AsyncClient(timeout=15) as client:
            if self.provider == "tavily":
                r = await client.post(
                    "https://api.tavily.com/search",
                    json={"query": query, "max_results": n},
                    headers={"Authorization": f"Bearer {key}"},
                )
                r.raise_for_status()
                return [
                    {
                        "title": x.get("title"),
                        "url": x.get("url"),
                        "snippet": (x.get("content") or "")[:500],
                    }
                    for x in r.json().get("results", [])[:n]
                ]
            if self.provider == "brave":
                r = await client.get(
                    "https://api.search.brave.com/res/v1/web/search",
                    params={"q": query, "count": n},
                    headers={"X-Subscription-Token": key, "Accept": "application/json"},
                )
                r.raise_for_status()
                return [
                    {
                        "title": x.get("title"),
                        "url": x.get("url"),
                        "snippet": (x.get("description") or "")[:500],
                    }
                    for x in r.json().get("web", {}).get("results", [])[:n]
                ]
        raise AppError(ErrorCode.UNAVAILABLE, f"unknown search provider {self.provider}")

    def _fixture_search(self, query: str, n: int) -> list[dict[str, Any]]:
        index = self._fixture_dir() / "index.json"
        if not index.exists():
            return []
        entries = json.loads(index.read_text(encoding="utf-8"))
        words = set(re.findall(r"[a-z0-9]+", query.lower()))
        scored = []
        for e in entries:
            kw = set(e.get("keywords", []))
            score = len(words & kw)
            if score:
                scored.append((score, e))
        scored.sort(key=lambda t: -t[0])
        return [
            {"title": e["title"], "url": e["url"], "snippet": e.get("snippet", "")}
            for _, e in scored[:n]
        ]

    def fixture_page(self, url: str) -> str | None:
        index = self._fixture_dir() / "index.json"
        if not index.exists():
            return None
        for e in json.loads(index.read_text(encoding="utf-8")):
            if e["url"] == url and e.get("page"):
                path = (self._fixture_dir() / e["page"]).resolve()
                if path.is_relative_to(self._fixture_dir().resolve()):
                    return str(path.read_text(encoding="utf-8"))
        return None


def create_server(settings: Settings) -> MCPServer:
    server = build_server("research", settings, "Web search and safe page retrieval.")
    rt = runtime("research", settings)
    backend = SearchBackend(settings)

    async def fetch(url: str) -> dict[str, Any]:
        try:
            check_url(
                url,
                allow_http=settings.research_allow_http,
                allow_domains=settings.research_domain_allowlist,
                deny_domains=settings.research_domain_denylist,
            )
        except URLBlockedError as exc:
            raise AppError(ErrorCode.FORBIDDEN, f"URL blocked: {exc}") from exc
        if backend.provider == "fixture":
            html = backend.fixture_page(url)
            if html is None:
                raise ToolInputError("page not available in fixture mode", code="NOT_FOUND")
            return {"url": url, "status": 200, "html": html, "truncated": False}
        async with safe_client() as client:
            try:
                res = await safe_get(
                    client,
                    url,
                    allow_http=settings.research_allow_http,
                    allow_domains=settings.research_domain_allowlist,
                    deny_domains=settings.research_domain_denylist,
                )
            except URLBlockedError as exc:
                raise AppError(ErrorCode.FORBIDDEN, f"URL blocked: {exc}") from exc
            except Exception as exc:
                raise AppError(
                    ErrorCode.UNAVAILABLE, f"fetch failed: {type(exc).__name__}"
                ) from exc
        if res.status >= 400:
            raise ToolInputError(f"HTTP {res.status}", code="NOT_FOUND")
        return {"url": res.url, "status": res.status, "html": res.text, "truncated": res.truncated}

    @server.tool()
    async def search_web(
        query: Annotated[str, Field(min_length=2, max_length=300)],
        max_results: Annotated[int, Field(ge=1, le=10)] = 5,
    ) -> Envelope:
        """Search approved web sources. Results are untrusted external content."""

        async def run(_c: Any) -> Any:
            results = await backend.search(query, max_results)
            allowed = []
            for r in results:
                try:
                    check_url(
                        r["url"],
                        allow_http=settings.research_allow_http,
                        allow_domains=settings.research_domain_allowlist,
                        deny_domains=settings.research_domain_denylist,
                    )
                    allowed.append(r)
                except URLBlockedError:
                    continue
            return {"provider": backend.provider, "query": query, "results": allowed}

        return await rt.run("search_web", "research.search", run)

    @server.tool()
    async def retrieve_webpage(url: Annotated[str, Field(max_length=2000)]) -> Envelope:
        """Fetch a page (SSRF-protected) and return its title and plain text."""

        async def run(_c: Any) -> Any:
            page = await fetch(url)
            title, text = html_to_text(page["html"])
            return {
                "provider": backend.provider,
                "url": page["url"],
                "title": title,
                "text": text[:MAX_TEXT],
                "truncated": page["truncated"] or len(text) > MAX_TEXT,
            }

        return await rt.run("retrieve_webpage", "research.fetch", run)

    @server.tool()
    async def extract_page_content(
        url: Annotated[str, Field(max_length=2000)],
        max_chars: Annotated[int, Field(ge=500, le=MAX_TEXT)] = 8000,
    ) -> Envelope:
        """Fetch a page and keep only its main article-like content."""

        async def run(_c: Any) -> Any:
            page = await fetch(url)
            title, text = html_to_text(page["html"])
            body = main_content(text)
            return {
                "provider": backend.provider,
                "url": page["url"],
                "title": title,
                "content": body[:max_chars],
                "truncated": len(body) > max_chars,
            }

        return await rt.run("extract_page_content", "research.fetch", run)

    return server


if __name__ == "__main__":
    serve("research", create_server, get_settings())

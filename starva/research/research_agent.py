"""Web research agent combining search, safe page fetching, and multi-source extraction."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from starva.browser.page_extractor import PageExtractor
from starva.config import ResearchConfig
from starva.research.search_provider import DuckDuckGoSearchProvider, SearchError, safe_http_get
from starva.safety.permissions import PermissionLevel
from starva.safety.url_validator import URLValidator
from starva.tools.tool_registry import ToolDefinition, ToolRegistry, ToolResult


class ResearchAgent:
    """Coordinates public web search and untrusted page content extraction."""

    def __init__(
        self,
        max_results: int = 5,
        request_timeout: int = 15,
        max_download_bytes: int = 2097152,
        url_validator: Optional[URLValidator] = None,
        search_provider: Optional[DuckDuckGoSearchProvider] = None,
    ) -> None:
        self.max_results = max_results
        self.request_timeout = request_timeout
        self.max_download_bytes = max_download_bytes
        self.url_validator = url_validator or URLValidator()
        self.search_provider = search_provider or DuckDuckGoSearchProvider(
            url_validator=self.url_validator,
            timeout=request_timeout,
            max_bytes=max_download_bytes,
        )

    def web_search(self, query: str, max_results: Optional[int] = None) -> ToolResult:
        """Search the web and return source titles, URLs, and sanitized snippets."""
        limit = max_results or self.max_results
        try:
            results = self.search_provider.search(query, max_results=limit)
        except SearchError as e:
            return ToolResult(success=False, message=str(e))

        payload = [{"title": r.title, "url": r.url, "snippet": r.snippet} for r in results]
        return ToolResult(
            success=True,
            message=f"Found {len(payload)} web result(s) for '{query}' (requires internet).",
            data={"query": query, "results": payload, "online_required": True},
        )

    def research_topic(self, query: str, max_sources: int = 3) -> ToolResult:
        """Search and fetch content from top public sources for multi-source comparison."""
        search_res = self.web_search(query, max_results=max(1, min(max_sources, self.max_results)))
        if not search_res.success:
            return search_res

        sources: List[Dict[str, Any]] = []
        for item in search_res.data.get("results", []):
            url = item["url"]
            try:
                final_url, html = safe_http_get(
                    url,
                    url_validator=self.url_validator,
                    timeout=self.request_timeout,
                    max_bytes=self.max_download_bytes,
                )
                extracted = PageExtractor.extract_from_html(html, url=final_url, max_chars=2500)
                sources.append({
                    "title": extracted.get("title") or item["title"],
                    "url": final_url,
                    "content": extracted.get("content", ""),
                })
            except SearchError as e:
                sources.append({
                    "title": item["title"],
                    "url": url,
                    "error": str(e),
                })

        return ToolResult(
            success=True,
            message=f"Collected {len(sources)} source(s) for '{query}'.",
            data={"query": query, "sources": sources, "online_required": True},
        )


def register_research_tools(registry: ToolRegistry, config: ResearchConfig) -> ResearchAgent:
    """Register web_search and research_topic tools into ToolRegistry."""
    agent = ResearchAgent(
        max_results=config.max_results,
        request_timeout=config.request_timeout,
        max_download_bytes=config.max_download_bytes,
    )

    registry.register(ToolDefinition(
        name="web_search",
        description="Search the web for public information (requires internet). Returns titles, URLs, and snippets.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
                "max_results": {"type": "integer", "description": "Maximum results to return."},
            },
            "required": ["query"],
        },
        permission_level=PermissionLevel.LOW,
        handler=agent.web_search,
    ))

    registry.register(ToolDefinition(
        name="research_topic",
        description="Search the web and extract content from multiple public sources for comparison.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Topic or question to research."},
                "max_sources": {"type": "integer", "description": "Number of sources to fetch (1-5)."},
            },
            "required": ["query"],
        },
        permission_level=PermissionLevel.LOW,
        handler=agent.research_topic,
    ))

    return agent

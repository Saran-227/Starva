"""STARVA Web Research Module (Phase 4)."""

from starva.research.research_agent import ResearchAgent, register_research_tools
from starva.research.search_provider import DuckDuckGoSearchProvider, SearchError, SearchResult

__all__ = [
    "DuckDuckGoSearchProvider",
    "ResearchAgent",
    "SearchError",
    "SearchResult",
    "register_research_tools",
]

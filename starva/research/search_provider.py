"""Free, configurable web search provider with SSRF, redirect, and size-limit guards."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Optional
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from starva.safety.untrusted_content import sanitize_untrusted_text
from starva.safety.url_validator import URLValidationError, URLValidator

logger = logging.getLogger(__name__)


class SearchError(Exception):
    """Raised when web search fails or is blocked."""
    pass


@dataclass
class SearchResult:
    """Represents a single web search result."""
    title: str
    url: str
    snippet: str


def safe_http_get(
    url: str,
    url_validator: URLValidator,
    timeout: int = 15,
    max_bytes: int = 2097152,
    max_redirects: int = 5,
    client: Optional[httpx.Client] = None,
) -> tuple[str, str]:
    """Perform a public HTTP GET with manual redirect validation and byte size limits.

    Returns (final_url, html_text).
    """
    current_url = url_validator.validate_url(url)
    headers = {"User-Agent": "STARVA-Research/1.0 (Local AI Assistant)"}

    owns_client = client is None
    http_client = client or httpx.Client(timeout=timeout, follow_redirects=False)

    try:
        for _ in range(max_redirects + 1):
            resp = http_client.get(current_url, headers=headers)

            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    raise SearchError("Redirect response missing Location header.")
                next_url = urljoin(current_url, location)
                current_url = url_validator.validate_redirect(next_url)
                continue

            if resp.status_code in (403, 429):
                raise SearchError(
                    f"Search or website blocked automated access (HTTP {resp.status_code})."
                )

            resp.raise_for_status()

            raw_bytes = resp.content
            if len(raw_bytes) > max_bytes:
                raw_bytes = raw_bytes[:max_bytes]

            text = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
            return current_url, text

        raise SearchError("Too many redirects encountered.")
    except URLValidationError as e:
        raise SearchError(f"Blocked URL or redirect: {e}") from e
    except httpx.TimeoutException as e:
        raise SearchError(f"Request timed out after {timeout}s.") from e
    except httpx.HTTPError as e:
        raise SearchError(f"HTTP request failed: {e}") from e
    finally:
        if owns_client:
            http_client.close()


class DuckDuckGoSearchProvider:
    """Free DuckDuckGo HTML search provider (no API key required)."""

    SEARCH_URL = "https://html.duckduckgo.com/html/"

    def __init__(
        self,
        url_validator: Optional[URLValidator] = None,
        timeout: int = 15,
        max_bytes: int = 2097152,
    ) -> None:
        self.url_validator = url_validator or URLValidator()
        self.timeout = timeout
        self.max_bytes = max_bytes

    @staticmethod
    def _clean_ddg_url(raw_href: str) -> str:
        """Extract target URL from DuckDuckGo redirect links if present."""
        if not raw_href:
            return ""
        if "duckduckgo.com/l/?" in raw_href:
            parsed = urlparse(raw_href)
            uddg = parse_qs(parsed.query).get("uddg")
            if uddg:
                return unquote(uddg[0])
        return raw_href

    def search(self, query: str, max_results: int = 5, client: Optional[httpx.Client] = None) -> List[SearchResult]:
        """Execute a web search and return structured, sanitized results."""
        q = (query or "").strip()
        if not q:
            raise SearchError("Search query cannot be empty.")

        self.url_validator.validate_url(self.SEARCH_URL)
        headers = {"User-Agent": "STARVA-Research/1.0 (Local AI Assistant)"}
        owns_client = client is None
        http_client = client or httpx.Client(timeout=self.timeout, follow_redirects=False)

        try:
            resp = http_client.post(self.SEARCH_URL, data={"q": q}, headers=headers)
            if resp.status_code in (403, 429):
                raise SearchError(f"Search provider rate-limited or blocked request (HTTP {resp.status_code}).")
            resp.raise_for_status()

            raw_bytes = resp.content[: self.max_bytes]
            html = raw_bytes.decode(resp.encoding or "utf-8", errors="replace")
        except httpx.TimeoutException as e:
            raise SearchError(f"Search request timed out after {self.timeout}s.") from e
        except httpx.HTTPError as e:
            raise SearchError(f"Search request failed: {e}") from e
        finally:
            if owns_client:
                http_client.close()

        if "anomaly-modal" in html.lower() or "bots use duckduckgo" in html.lower():
            raise SearchError("Search provider presented an anti-bot/CAPTCHA challenge; cannot proceed.")

        soup = BeautifulSoup(html, "html.parser")
        results: List[SearchResult] = []
        for item in soup.select(".result"):
            link_tag = item.select_one(".result__a")
            if not link_tag:
                continue
            href = self._clean_ddg_url(str(link_tag.get("href", "")).strip())
            if not href.lower().startswith(("http://", "https://")):
                continue
            title = link_tag.get_text(" ", strip=True)
            snippet_tag = item.select_one(".result__snippet")
            snippet = snippet_tag.get_text(" ", strip=True) if snippet_tag else ""
            results.append(
                SearchResult(
                    title=sanitize_untrusted_text(title, max_chars=250),
                    url=href,
                    snippet=sanitize_untrusted_text(snippet, max_chars=500),
                )
            )
            if len(results) >= max_results:
                break

        return results

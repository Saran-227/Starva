"""Safe HTML/DOM content extraction treating all webpage text as untrusted data."""

from __future__ import annotations

from typing import Any, Dict, List
from bs4 import BeautifulSoup

from starva.safety.untrusted_content import detect_prompt_injection, sanitize_untrusted_text


class PageExtractor:
    """Extracts structured, sanitized text from HTML pages."""

    @staticmethod
    def extract_from_html(html: str, url: str = "", title: str = "", max_chars: int = 6000) -> Dict[str, Any]:
        """Extract title, headings, paragraphs, links, and sanitized text from HTML.

        Never extracts cookies, hidden tokens, password inputs, or auth headers.
        """
        soup = BeautifulSoup(html or "", "html.parser")

        # Strip non-visible / executable tags
        for tag in soup(["script", "style", "noscript", "iframe", "svg"]):
            tag.decompose()

        page_title = title.strip() if title else (soup.title.get_text(strip=True) if soup.title else "")

        headings: List[str] = []
        for h in soup.find_all(["h1", "h2", "h3"]):
            txt = h.get_text(" ", strip=True)
            if txt and len(headings) < 20:
                headings.append(txt[:200])

        paragraphs: List[str] = []
        for p in soup.find_all("p"):
            txt = p.get_text(" ", strip=True)
            if txt and len(paragraphs) < 25:
                paragraphs.append(txt[:500])

        links: List[Dict[str, str]] = []
        for a in soup.find_all("a", href=True):
            href = str(a["href"]).strip()
            if not href.lower().startswith(("http://", "https://")):
                continue
            label = a.get_text(" ", strip=True)[:120]
            links.append({"text": label or href, "url": href})
            if len(links) >= 25:
                break

        raw_text = soup.get_text("\n", strip=True)
        has_injection, _ = detect_prompt_injection(raw_text)
        safe_content = sanitize_untrusted_text(raw_text, max_chars=max_chars)

        return {
            "url": url,
            "title": sanitize_untrusted_text(page_title, max_chars=300) if page_title else "",
            "headings": [sanitize_untrusted_text(h, max_chars=250) for h in headings],
            "paragraphs": [sanitize_untrusted_text(p, max_chars=600) for p in paragraphs],
            "links": links,
            "content": safe_content,
            "injection_detected": has_injection,
        }

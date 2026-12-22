"""STARVA Browser Automation Module (Phase 4)."""

from starva.browser.browser_manager import BrowserError, BrowserManager
from starva.browser.browser_tools import register_browser_tools
from starva.browser.page_extractor import PageExtractor

__all__ = [
    "BrowserError",
    "BrowserManager",
    "PageExtractor",
    "register_browser_tools",
]

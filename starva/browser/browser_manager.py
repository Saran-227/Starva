"""Playwright Chromium session manager with SSRF, redirect, and action guards."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Dict, Optional

from starva.browser.page_extractor import PageExtractor
from starva.safety.path_validator import PathValidationError, PathValidator
from starva.safety.url_validator import URLValidationError, URLValidator
from starva.tools.tool_registry import ToolResult

logger = logging.getLogger(__name__)

# Actions that are strictly prohibited in automated browser sessions
PROHIBITED_BROWSER_KEYWORDS = {
    "purchase", "buy now", "place order", "checkout", "pay now", "payment",
    "credit card", "bank transfer", "wire transfer", "delete account",
    "change password", "disable 2fa",
}

# Consequential click/submit keywords requiring explicit user confirmation
CONSEQUENTIAL_ACTION_KEYWORDS = {
    "submit", "send", "publish", "post", "delete", "remove", "confirm",
    "apply", "save changes", "sign out", "log out", "unsubscribe", "update profile",
}


class BrowserError(Exception):
    """Raised when browser session or navigation fails."""
    pass


class BrowserManager:
    """Manages a controlled Playwright Chromium browser session."""

    def __init__(
        self,
        headless: bool = False,
        default_timeout_ms: int = 15000,
        screenshot_dir: str | Path = "data/screenshots",
        url_validator: Optional[URLValidator] = None,
        path_validator: Optional[PathValidator] = None,
    ) -> None:
        self.headless = headless
        self.default_timeout_ms = default_timeout_ms
        self.screenshot_dir = screenshot_dir
        self.url_validator = url_validator or URLValidator()
        self.path_validator = path_validator or PathValidator()

        self._playwright = None
        self._browser = None
        self._context = None
        self._page = None

    @property
    def is_open(self) -> bool:
        return self._page is not None and self._browser is not None

    def _route_guard(self, route: Any) -> None:
        """Validate every network request/redirect against SSRF rules."""
        req_url = route.request.url
        try:
            self.url_validator.validate_redirect(req_url)
            route.continue_()
        except URLValidationError as e:
            logger.warning("Blocked browser request/redirect to '%s': %s", req_url, e)
            route.abort()

    def open_session(self) -> ToolResult:
        """Start a Playwright Chromium browser session if not already open."""
        if self.is_open:
            return ToolResult(success=True, message="Browser session is already open.")

        try:
            from playwright.sync_api import sync_playwright
            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=self.headless)
            self._context = self._browser.new_context()
            self._page = self._context.new_page()
            self._page.set_default_timeout(self.default_timeout_ms)
            self._page.route("**/*", self._route_guard)
            return ToolResult(success=True, message="Opened Chromium browser session.")
        except Exception as e:
            self.close_session()
            return ToolResult(success=False, message=f"Failed to start browser session: {e}")

    def close_session(self) -> ToolResult:
        """Close the active browser session and release resources cleanly."""
        try:
            if self._context is not None:
                self._context.close()
        except Exception:
            pass
        try:
            if self._browser is not None:
                self._browser.close()
        except Exception:
            pass
        try:
            if self._playwright is not None:
                self._playwright.stop()
        except Exception:
            pass
        finally:
            self._page = None
            self._context = None
            self._browser = None
            self._playwright = None

        return ToolResult(success=True, message="Closed browser session.")

    def _ensure_open(self) -> Optional[ToolResult]:
        if not self.is_open:
            res = self.open_session()
            if not res.success:
                return res
        return None

    def navigate(self, url: str) -> ToolResult:
        """Navigate to a validated public HTTP/HTTPS URL and validate final redirect URL."""
        try:
            safe_url = self.url_validator.validate_url(url)
        except URLValidationError as e:
            return ToolResult(success=False, message=str(e))

        err = self._ensure_open()
        if err:
            return err

        assert self._page is not None
        try:
            self._page.goto(safe_url, wait_until="domcontentloaded", timeout=self.default_timeout_ms)
            final_url = self._page.url
            # Re-validate final destination after any redirects
            self.url_validator.validate_redirect(final_url)
            title = self._page.title()
            return ToolResult(
                success=True,
                message=f"Navigated to '{final_url}'.",
                data={"url": final_url, "title": title},
            )
        except URLValidationError as e:
            return ToolResult(success=False, message=f"Redirect blocked: {e}")
        except Exception as e:
            return ToolResult(success=False, message=f"Navigation failed: {e}")

    def read_page(self) -> ToolResult:
        """Extract sanitized visible content, headings, and links from the active page."""
        if not self.is_open or self._page is None:
            return ToolResult(success=False, message="No active browser page. Navigate to a URL first.")

        try:
            url = self._page.url
            self.url_validator.validate_url(url)
            title = self._page.title()
            html = self._page.content()
            extracted = PageExtractor.extract_from_html(html, url=url, title=title)
            return ToolResult(
                success=True,
                message=f"Extracted page content from '{url}'.",
                data=extracted,
            )
        except Exception as e:
            return ToolResult(success=False, message=f"Failed to read page: {e}")

    @staticmethod
    def _classify_element_risk(label_text: str) -> str:
        """Return 'PROHIBITED', 'CONFIRM', or 'ALLOW' for a browser click/submit target."""
        low = (label_text or "").lower()
        for kw in PROHIBITED_BROWSER_KEYWORDS:
            if kw in low:
                return "PROHIBITED"
        for kw in CONSEQUENTIAL_ACTION_KEYWORDS:
            if kw in low:
                return "CONFIRM"
        return "ALLOW"

    def click(self, selector: str, confirmed: bool = False) -> ToolResult:
        """Click an element after inspecting its text/attributes for safety."""
        if not self.is_open or self._page is None:
            return ToolResult(success=False, message="No active browser page.")

        sel = (selector or "").strip()
        if not sel:
            return ToolResult(success=False, message="Selector cannot be empty.")

        try:
            locator = self._page.locator(sel).first
            elem_text = ""
            try:
                elem_text = " ".join([
                    locator.inner_text(timeout=2000) or "",
                    locator.get_attribute("aria-label") or "",
                    locator.get_attribute("type") or "",
                    locator.get_attribute("name") or "",
                ])
            except Exception:
                elem_text = sel

            risk = self._classify_element_risk(f"{sel} {elem_text}")
            if risk == "PROHIBITED":
                return ToolResult(
                    success=False,
                    message="This browser action (purchase/payment/account change) is prohibited by security policy.",
                )

            if risk == "CONFIRM" and not confirmed:
                return ToolResult(
                    success=False,
                    message=f"Confirmation required before clicking '{sel}'.",
                    requires_confirmation=True,
                    confirmation_prompt=(
                        f"Clicking '{sel}' appears to be a consequential action ({elem_text.strip()[:60]}). "
                        f"Say 'Yes, click {sel}' to confirm."
                    ),
                    confirmation_keywords=[sel, "click"],
                )

            locator.click(timeout=self.default_timeout_ms)
            self.url_validator.validate_redirect(self._page.url)
            return ToolResult(
                success=True,
                message=f"Clicked '{sel}'.",
                data={"selector": sel, "url": self._page.url},
            )
        except URLValidationError as e:
            return ToolResult(success=False, message=f"Post-click redirect blocked: {e}")
        except Exception as e:
            return ToolResult(success=False, message=f"Click failed: {e}")

    def fill(self, selector: str, value: str) -> ToolResult:
        """Fill a form input field without submitting or logging sensitive values."""
        if not self.is_open or self._page is None:
            return ToolResult(success=False, message="No active browser page.")

        sel = (selector or "").strip()
        if not sel:
            return ToolResult(success=False, message="Selector cannot be empty.")

        try:
            locator = self._page.locator(sel).first
            input_type = (locator.get_attribute("type") or "").lower()
            if input_type == "password":
                return ToolResult(
                    success=False,
                    message="Filling password fields automatically is blocked by security policy.",
                )
            locator.fill(value, timeout=self.default_timeout_ms)
            return ToolResult(success=True, message=f"Filled input '{sel}'.", data={"selector": sel})
        except Exception as e:
            return ToolResult(success=False, message=f"Fill failed: {e}")

    def submit_form(self, selector: str, confirmed: bool = False) -> ToolResult:
        """Submit a form only after explicit user confirmation."""
        if not self.is_open or self._page is None:
            return ToolResult(success=False, message="No active browser page.")

        sel = (selector or "").strip()
        if not sel:
            return ToolResult(success=False, message="Selector cannot be empty.")

        risk = self._classify_element_risk(sel)
        if risk == "PROHIBITED":
            return ToolResult(
                success=False,
                message="Submitting financial, purchase, or account-change forms is prohibited.",
            )

        if not confirmed:
            return ToolResult(
                success=False,
                message=f"Confirmation required before submitting form '{sel}'.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"Are you sure you want me to submit '{sel}'? "
                    f"Say 'Yes, submit {sel}' to confirm."
                ),
                confirmation_keywords=[sel, "submit"],
            )

        try:
            self._page.locator(sel).first.click(timeout=self.default_timeout_ms)
            self.url_validator.validate_redirect(self._page.url)
            return ToolResult(
                success=True,
                message=f"Submitted '{sel}'.",
                data={"selector": sel, "url": self._page.url},
            )
        except URLValidationError as e:
            return ToolResult(success=False, message=f"Post-submit redirect blocked: {e}")
        except Exception as e:
            return ToolResult(success=False, message=f"Form submission failed: {e}")

    def scroll(self, direction: str = "down", pixels: int = 500) -> ToolResult:
        """Scroll the active browser page up or down."""
        if not self.is_open or self._page is None:
            return ToolResult(success=False, message="No active browser page.")

        delta = abs(int(pixels))
        if (direction or "down").strip().lower() == "up":
            delta = -delta

        try:
            self._page.mouse.wheel(0, delta)
            return ToolResult(success=True, message=f"Scrolled {direction} by {abs(delta)}px.")
        except Exception as e:
            return ToolResult(success=False, message=f"Scroll failed: {e}")

    def screenshot(self, destination: Optional[str] = None) -> ToolResult:
        """Capture a screenshot of the active browser page into an allowed directory."""
        if not self.is_open or self._page is None:
            return ToolResult(success=False, message="No active browser page.")

        try:
            target_dir = self.path_validator.resolve_and_validate(destination or self.screenshot_dir)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        target_dir.mkdir(parents=True, exist_ok=True)
        out_path = target_dir / f"browser_{time.strftime('%Y%m%d_%H%M%S')}.png"
        try:
            self._page.screenshot(path=str(out_path))
            return ToolResult(
                success=True,
                message=f"Browser screenshot saved to '{out_path}'.",
                data={"path": str(out_path)},
            )
        except Exception as e:
            return ToolResult(success=False, message=f"Browser screenshot failed: {e}")

"""Registers Playwright browser automation tools into ToolRegistry."""

from __future__ import annotations

from starva.browser.browser_manager import BrowserManager
from starva.config import BrowserConfig
from starva.safety.path_validator import PathValidator
from starva.safety.permissions import PermissionLevel
from starva.safety.url_validator import URLValidator
from starva.tools.tool_registry import ToolDefinition, ToolRegistry


def register_browser_tools(registry: ToolRegistry, config: BrowserConfig) -> BrowserManager:
    """Create a BrowserManager and register all browser tools into `registry`."""
    manager = BrowserManager(
        headless=config.headless,
        default_timeout_ms=config.default_timeout_ms,
        screenshot_dir=config.screenshot_dir,
        url_validator=URLValidator(blocked_domains=config.blocked_domains),
        path_validator=PathValidator(),
    )

    registry.register(ToolDefinition(
        name="browser_open",
        description="Open a new Chromium browser session.",
        parameters={"type": "object", "properties": {}, "required": []},
        permission_level=PermissionLevel.LOW,
        handler=manager.open_session,
    ))

    registry.register(ToolDefinition(
        name="browser_navigate",
        description="Navigate the browser to a public HTTP/HTTPS URL.",
        parameters={
            "type": "object",
            "properties": {"url": {"type": "string", "description": "Public https:// or http:// URL."}},
            "required": ["url"],
        },
        permission_level=PermissionLevel.LOW,
        handler=manager.navigate,
    ))

    registry.register(ToolDefinition(
        name="browser_read_page",
        description="Read the title, headings, paragraphs, and links of the active webpage.",
        parameters={"type": "object", "properties": {}, "required": []},
        permission_level=PermissionLevel.LOW,
        handler=manager.read_page,
    ))

    registry.register(ToolDefinition(
        name="browser_click",
        description="Click a button or link on the active webpage by CSS/text selector.",
        parameters={
            "type": "object",
            "properties": {"selector": {"type": "string", "description": "CSS or text selector."}},
            "required": ["selector"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=manager.click,
    ))

    registry.register(ToolDefinition(
        name="browser_fill",
        description="Fill a non-password input field on the active webpage.",
        parameters={
            "type": "object",
            "properties": {
                "selector": {"type": "string", "description": "Input selector."},
                "value": {"type": "string", "description": "Value to enter."},
            },
            "required": ["selector", "value"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=manager.fill,
    ))

    registry.register(ToolDefinition(
        name="browser_submit",
        description="Submit a form on the active webpage (requires explicit user confirmation).",
        parameters={
            "type": "object",
            "properties": {"selector": {"type": "string", "description": "Submit button or form selector."}},
            "required": ["selector"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=manager.submit_form,
    ))

    registry.register(ToolDefinition(
        name="browser_scroll",
        description="Scroll the active webpage up or down.",
        parameters={
            "type": "object",
            "properties": {
                "direction": {"type": "string", "description": "'up' or 'down'."},
                "pixels": {"type": "integer", "description": "Pixels to scroll."},
            },
            "required": [],
        },
        permission_level=PermissionLevel.LOW,
        handler=manager.scroll,
    ))

    registry.register(ToolDefinition(
        name="browser_screenshot",
        description="Capture a screenshot of the active webpage.",
        parameters={
            "type": "object",
            "properties": {"destination": {"type": "string", "description": "Optional allowed directory."}},
            "required": [],
        },
        permission_level=PermissionLevel.LOW,
        handler=manager.screenshot,
    ))

    registry.register(ToolDefinition(
        name="browser_close",
        description="Close the active browser session.",
        parameters={"type": "object", "properties": {}, "required": []},
        permission_level=PermissionLevel.LOW,
        handler=manager.close_session,
    ))

    return manager

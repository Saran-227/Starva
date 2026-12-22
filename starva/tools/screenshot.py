"""Controlled local screenshot capture for STARVA."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Optional

from starva.safety.path_validator import PathValidationError, PathValidator
from starva.tools.tool_registry import ToolResult

logger = logging.getLogger(__name__)


class ScreenshotTool:
    """Captures the screen on explicit user request and saves to an allowed directory."""

    def __init__(
        self,
        screenshot_dir: str | Path = "data/screenshots",
        path_validator: Optional[PathValidator] = None,
    ) -> None:
        self.screenshot_dir = screenshot_dir
        self.validator = path_validator or PathValidator()

    @staticmethod
    def _get_pyautogui():
        import pyautogui
        return pyautogui

    def take_screenshot(self, destination: Optional[str] = None) -> ToolResult:
        """Capture the current screen and save it as a PNG file."""
        target_dir_raw = destination or self.screenshot_dir
        try:
            target_dir = self.validator.resolve_and_validate(target_dir_raw)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        target_dir.mkdir(parents=True, exist_ok=True)
        filename = f"screenshot_{time.strftime('%Y%m%d_%H%M%S')}.png"
        output_path = target_dir / filename

        try:
            pag = self._get_pyautogui()
            image = pag.screenshot()
            image.save(str(output_path))
        except Exception as e:
            logger.error("Screenshot capture failed: %s", e)
            return ToolResult(success=False, message=f"Failed to take screenshot: {e}")

        logger.info("Screenshot saved to '%s'.", output_path)
        return ToolResult(
            success=True,
            message=f"Screenshot saved to '{output_path}'.",
            data={"path": str(output_path)},
        )

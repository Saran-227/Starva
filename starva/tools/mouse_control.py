"""Controlled Windows mouse automation for STARVA."""

from __future__ import annotations

import logging
from typing import Optional, Tuple

from starva.tools.tool_registry import ToolResult

logger = logging.getLogger(__name__)


class MouseControl:
    """Performs screen-bounded mouse movement, clicking, and scrolling."""

    def __init__(
        self,
        move_duration: float = 0.2,
        failsafe: bool = True,
        max_scroll_amount: int = 20,
    ) -> None:
        self.move_duration = move_duration
        self.failsafe = failsafe
        self.max_scroll_amount = max_scroll_amount

    @staticmethod
    def _get_pyautogui():
        import pyautogui
        return pyautogui

    def _validate_coordinates(self, pag, x: int, y: int) -> Optional[str]:
        """Verify coordinates fall within the primary screen resolution."""
        width, height = pag.size()
        if x < 0 or y < 0 or x >= width or y >= height:
            return f"Coordinates ({x}, {y}) are outside screen bounds ({width}x{height})."
        return None

    def move(self, x: int, y: int) -> ToolResult:
        """Move the mouse cursor to validated screen coordinates."""
        try:
            pag = self._get_pyautogui()
            pag.FAILSAFE = self.failsafe
            err = self._validate_coordinates(pag, int(x), int(y))
            if err:
                return ToolResult(success=False, message=err)

            pag.moveTo(int(x), int(y), duration=self.move_duration)
            return ToolResult(
                success=True,
                message=f"Moved cursor to ({x}, {y}).",
                data={"x": int(x), "y": int(y)},
            )
        except Exception as e:
            logger.error("Mouse move failed: %s", e)
            return ToolResult(success=False, message=f"Mouse move failed: {e}")

    def click(
        self,
        x: Optional[int] = None,
        y: Optional[int] = None,
        button: str = "left",
        clicks: int = 1,
    ) -> ToolResult:
        """Click at current position or validated coordinates."""
        btn = (button or "left").strip().lower()
        if btn not in {"left", "right", "middle"}:
            return ToolResult(success=False, message=f"Invalid mouse button '{button}'.")
        if clicks not in {1, 2}:
            return ToolResult(success=False, message="Clicks must be 1 or 2.")

        try:
            pag = self._get_pyautogui()
            pag.FAILSAFE = self.failsafe
            if x is not None and y is not None:
                err = self._validate_coordinates(pag, int(x), int(y))
                if err:
                    return ToolResult(success=False, message=err)
                pag.click(x=int(x), y=int(y), clicks=clicks, button=btn)
                pos_desc = f"({x}, {y})"
            else:
                pag.click(clicks=clicks, button=btn)
                pos_desc = "current position"

            return ToolResult(
                success=True,
                message=f"Performed {btn} click (x{clicks}) at {pos_desc}.",
                data={"x": x, "y": y, "button": btn, "clicks": clicks},
            )
        except Exception as e:
            logger.error("Mouse click failed: %s", e)
            return ToolResult(success=False, message=f"Mouse click failed: {e}")

    def scroll(self, amount: int) -> ToolResult:
        """Scroll vertically within configured scroll limits (positive=up, negative=down)."""
        val = int(amount)
        if abs(val) > self.max_scroll_amount:
            val = self.max_scroll_amount if val > 0 else -self.max_scroll_amount

        try:
            pag = self._get_pyautogui()
            pag.FAILSAFE = self.failsafe
            pag.scroll(val)
            direction = "up" if val > 0 else "down"
            return ToolResult(
                success=True,
                message=f"Scrolled {direction} by {abs(val)}.",
                data={"amount": val},
            )
        except Exception as e:
            logger.error("Mouse scroll failed: %s", e)
            return ToolResult(success=False, message=f"Mouse scroll failed: {e}")

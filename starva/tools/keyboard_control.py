"""Controlled Windows keyboard automation for STARVA."""

from __future__ import annotations

import logging
import re
from typing import List

from starva.tools.tool_registry import ToolResult

logger = logging.getLogger(__name__)

ALLOWED_KEYS = {
    "enter", "return", "escape", "esc", "tab", "space", "backspace", "delete",
    "up", "down", "left", "right", "home", "end", "pageup", "pagedown",
    "ctrl", "alt", "shift", "win", "f1", "f2", "f3", "f4", "f5", "f11",
    "a", "c", "v", "x", "z", "y", "s", "d", "w", "f",
}

BLOCKED_HOTKEYS = {
    ("ctrl", "alt", "delete"),
    ("ctrl", "alt", "del"),
    ("win", "r"),
}


class KeyboardControl:
    """Performs validated keyboard typing, key presses, and safe shortcuts."""

    def __init__(self, max_type_length: int = 500, failsafe: bool = True) -> None:
        self.max_type_length = max_type_length
        self.failsafe = failsafe

    @staticmethod
    def _get_pyautogui():
        import pyautogui
        return pyautogui

    def type_text(self, text: str, press_enter: bool = False) -> ToolResult:
        """Type sanitized text into the currently focused window."""
        if not text:
            return ToolResult(success=False, message="No text provided to type.")

        # Strip control characters
        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
        if len(cleaned) > self.max_type_length:
            return ToolResult(
                success=False,
                message=f"Text exceeds maximum allowed length of {self.max_type_length} characters.",
            )

        try:
            pag = self._get_pyautogui()
            pag.FAILSAFE = self.failsafe
            pag.write(cleaned, interval=0.01)
            if press_enter:
                pag.press("enter")
            return ToolResult(
                success=True,
                message=f"Typed {len(cleaned)} character(s).",
                data={"length": len(cleaned), "pressed_enter": press_enter},
            )
        except Exception as e:
            logger.error("Keyboard type_text failed: %s", e)
            return ToolResult(success=False, message=f"Keyboard input failed: {e}")

    def press_key(self, key: str) -> ToolResult:
        """Press a single validated key (e.g., enter, escape, tab, up, down)."""
        norm = (key or "").strip().lower()
        if norm not in ALLOWED_KEYS:
            return ToolResult(success=False, message=f"Key '{key}' is not in the allowed key list.")

        try:
            pag = self._get_pyautogui()
            pag.FAILSAFE = self.failsafe
            pag.press(norm)
            return ToolResult(success=True, message=f"Pressed '{norm}'.", data={"key": norm})
        except Exception as e:
            logger.error("Keyboard press_key failed: %s", e)
            return ToolResult(success=False, message=f"Key press failed: {e}")

    def hotkey(self, keys: List[str]) -> ToolResult:
        """Execute a validated keyboard shortcut (e.g., ['ctrl', 'c'], ['alt', 'tab'])."""
        if not keys or len(keys) > 3:
            return ToolResult(success=False, message="Hotkey must contain between 1 and 3 keys.")

        norm_keys = [k.strip().lower() for k in keys if k and k.strip()]
        if tuple(norm_keys) in BLOCKED_HOTKEYS:
            return ToolResult(
                success=False,
                message=f"Hotkey {'+'.join(norm_keys)} is blocked by security policy.",
            )

        if not norm_keys or any(k not in ALLOWED_KEYS for k in norm_keys):
            return ToolResult(success=False, message=f"One or more keys in {keys} are not allowed.")

        try:
            pag = self._get_pyautogui()
            pag.FAILSAFE = self.failsafe
            pag.hotkey(*norm_keys)
            return ToolResult(
                success=True,
                message=f"Executed shortcut {'+'.join(norm_keys)}.",
                data={"keys": norm_keys},
            )
        except Exception as e:
            logger.error("Keyboard hotkey failed: %s", e)
            return ToolResult(success=False, message=f"Shortcut failed: {e}")

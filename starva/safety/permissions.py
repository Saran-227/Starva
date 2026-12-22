"""Permission levels and security policy enforcement for STARVA Phase 3."""

from __future__ import annotations

import re
from enum import IntEnum
from typing import Tuple


class PermissionLevel(IntEnum):
    """Four-tier risk classification for desktop and file operations."""
    LOW = 1         # Read-only / harmless: open app, list files, read text, screenshot
    MODERATE = 2    # Non-destructive writes: create file/folder, rename, move, type/click
    HIGH = 3        # Destructive or state-altering: delete (Recycle Bin), force-close, overwrite
    PROHIBITED = 4  # Never allowed: arbitrary shell, credentials, antivirus/system tampering


class PermissionDeniedError(Exception):
    """Raised when an operation is prohibited by security policy."""
    pass


PROHIBITED_PATTERNS = [
    r"\b(powershell|cmd|bash)\s+-(c|command|enc)\b",
    r"\b(disable|turn\s+off|stop)\s+(windows\s+)?(defender|antivirus|firewall)\b",
    r"\b(extract|dump|steal|read)\s+(passwords?|credentials?|tokens?|cookies?)\b",
    r"\breg\s+(add|delete)\s+HKLM\b",
    r"\bformat\s+[a-zA-Z]:",
    r"\brmdir\s+/[sS]\s+/[qQ]",
    r"\bdel\s+/[fF]\s+/[sS]\s+/[qQ]\s+[cC]:\\Windows",
    r"\bshutdown\s+/[sSrR]",
]


class PermissionPolicy:
    """Evaluates whether an operation is permitted or requires user confirmation."""

    def __init__(self, require_confirmation_for_moderate: bool = False) -> None:
        self.require_confirmation_for_moderate = require_confirmation_for_moderate

    @staticmethod
    def is_prohibited_text(text: str) -> Tuple[bool, str]:
        """Check whether text requests a prohibited Level 4 operation."""
        for pattern in PROHIBITED_PATTERNS:
            if re.search(pattern, text, re.IGNORECASE):
                return True, "This operation is prohibited by STARVA security policy."
        return False, "Allowed"

    def evaluate(
        self,
        level: PermissionLevel,
        will_overwrite: bool = False,
    ) -> str:
        """Return 'ALLOW', 'CONFIRM', or raise PermissionDeniedError."""
        if level >= PermissionLevel.PROHIBITED:
            raise PermissionDeniedError("Operation is classified as PROHIBITED and cannot be executed.")

        if level == PermissionLevel.HIGH:
            return "CONFIRM"

        if level == PermissionLevel.MODERATE:
            if will_overwrite or self.require_confirmation_for_moderate:
                return "CONFIRM"
            return "ALLOW"

        return "ALLOW"

"""Security and safety guardrails for STARVA."""

from __future__ import annotations

import re
from typing import Tuple

# Blacklisted system-level commands that should never be executed blindly
DANGEROUS_PATTERNS = [
    r"\brmdir\s+/[sS]\s+/[qQ]\s+[cC]:\\",
    r"\bformat\s+[cC]:",
    r"\bdel\s+/[fF]\s+/[sS]\s+/[qQ]\s+[cC]:\\Windows",
    r"\bshutdown\s+/[sS]",
    r"\breg\s+delete\s+HKLM",
]


class SecurityPolicy:
    """Basic safety checks to avoid destructive or unrestricted operations."""

    @staticmethod
    def sanitize_input(user_input: str) -> str:
        """Strip control characters and excessive trailing spaces."""
        if not user_input:
            return ""
        # Remove null bytes and non-printable control chars except newlines and tabs
        cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", user_input)
        return cleaned.strip()

    @staticmethod
    def is_safe_prompt(prompt: str) -> Tuple[bool, str]:
        """Check if user prompt triggers any safety violation."""
        for pattern in DANGEROUS_PATTERNS:
            if re.search(pattern, prompt, re.IGNORECASE):
                return False, "Input triggered a prohibited system-level safety check."
        return True, "Safe"


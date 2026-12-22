"""Security and safety guardrails for STARVA."""

from __future__ import annotations

import re
from typing import Tuple

from starva.safety.confirmation_manager import (
    ConfirmationManager,
    PendingAction,
    compute_action_signature,
)
from starva.safety.path_validator import PathValidationError, PathValidator
from starva.safety.permissions import (
    PermissionDeniedError,
    PermissionLevel,
    PermissionPolicy,
)
from starva.safety.untrusted_content import detect_prompt_injection, sanitize_untrusted_text
from starva.safety.url_validator import URLValidationError, URLValidator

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
        is_prohibited, reason = PermissionPolicy.is_prohibited_text(prompt)
        if is_prohibited:
            return False, reason
        return True, "Safe"


__all__ = [
    "ConfirmationManager",
    "PathValidationError",
    "PathValidator",
    "PendingAction",
    "PermissionDeniedError",
    "PermissionLevel",
    "PermissionPolicy",
    "SecurityPolicy",
    "URLValidationError",
    "URLValidator",
    "compute_action_signature",
    "detect_prompt_injection",
    "sanitize_untrusted_text",
]

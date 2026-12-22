"""Security, permissions, path/URL validation, and confirmation management for STARVA."""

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

__all__ = [
    "ConfirmationManager",
    "PathValidationError",
    "PathValidator",
    "PendingAction",
    "PermissionDeniedError",
    "PermissionLevel",
    "PermissionPolicy",
    "URLValidationError",
    "URLValidator",
    "compute_action_signature",
    "detect_prompt_injection",
    "sanitize_untrusted_text",
]

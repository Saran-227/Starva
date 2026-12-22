"""Security, permissions, path validation, and confirmation management for STARVA."""

from starva.safety.confirmation_manager import ConfirmationManager, PendingAction
from starva.safety.path_validator import PathValidationError, PathValidator
from starva.safety.permissions import (
    PermissionDeniedError,
    PermissionLevel,
    PermissionPolicy,
)

__all__ = [
    "ConfirmationManager",
    "PathValidationError",
    "PathValidator",
    "PendingAction",
    "PermissionDeniedError",
    "PermissionLevel",
    "PermissionPolicy",
]

"""Authorized coding workspace manager with symlink and traversal protection."""

from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Optional

from starva.safety.path_validator import BASE_DIR, PathValidationError, PathValidator


class WorkspaceManager:
    """Restricts coding operations strictly to explicitly authorized project directories."""

    def __init__(self, authorized_workspaces: Optional[Iterable[str | Path]] = None) -> None:
        raw_list = [str(p).strip() for p in (authorized_workspaces or []) if str(p).strip()]
        if not raw_list:
            # Never auto-authorize Desktop/Documents/Downloads for coding edits
            raw_list = [str(BASE_DIR)]

        self.workspaces: List[Path] = [Path(p).expanduser().resolve() for p in raw_list]
        self.validator = PathValidator(allowed_directories=self.workspaces)

    def validate_workspace_path(
        self,
        raw_path: str | Path,
        base_workspace: Optional[str | Path] = None,
    ) -> Path:
        """Resolve and validate a path inside an authorized workspace, rejecting symlinks."""
        raw_str = str(raw_path or "").strip()
        if not raw_str or "\x00" in raw_str:
            raise PathValidationError("Path cannot be empty or contain null bytes.")

        if ".." in Path(raw_str).parts:
            raise PathValidationError(f"Path traversal ('..') is not allowed: '{raw_str}'")

        if Path(raw_str).is_absolute():
            candidate = Path(raw_str)
        elif base_workspace is not None:
            base_resolved = self.validate_workspace_path(base_workspace)
            candidate = base_resolved / raw_str
        else:
            candidate = self.workspaces[0] / raw_str

        # Reject any symlink component before resolution
        probe = candidate
        while True:
            if probe.is_symlink():
                raise PathValidationError(f"Symlink escape is not allowed: '{probe}'")
            if probe.parent == probe:
                break
            probe = probe.parent

        return self.validator.resolve_and_validate(candidate)

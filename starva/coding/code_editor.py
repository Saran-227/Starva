"""Atomic code file creator/editor with automatic backups and change tracking."""

from __future__ import annotations

import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from send2trash import send2trash

from starva.coding.backup_manager import BackupManager
from starva.coding.workspace_manager import WorkspaceManager
from starva.safety.path_validator import PathValidationError
from starva.tools.tool_registry import ToolResult


@dataclass
class ChangeRecord:
    """Audit entry for a coding modification."""
    action: str
    path: str
    backup_path: Optional[str]
    summary: str


class CodeEditor:
    """Performs atomic file writes, pre-edit backups, and change tracking."""

    def __init__(
        self,
        workspace_manager: WorkspaceManager,
        backup_manager: Optional[BackupManager] = None,
    ) -> None:
        self.workspace_manager = workspace_manager
        self.backup_manager = backup_manager or BackupManager()
        self.changes: List[ChangeRecord] = []

    @staticmethod
    def _atomic_write(target: Path, content: str) -> None:
        """Write text atomically using a temporary file in the same directory + os.replace."""
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
                f.write(content)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, str(target))
        except Exception:
            try:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def create_code_file(
        self,
        path: str,
        content: str,
        overwrite: bool = False,
        confirmed: bool = False,
    ) -> ToolResult:
        """Create a new code file atomically; never silently overwrites existing files."""
        try:
            target = self.workspace_manager.validate_workspace_path(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if target.exists():
            if not (overwrite and confirmed):
                return ToolResult(
                    success=False,
                    message=f"File '{target.name}' already exists.",
                    requires_confirmation=True,
                    confirmation_prompt=(
                        f"File '{target.name}' already exists. Overwriting will replace its contents. "
                        f"Say 'Yes, overwrite {target.name}' to confirm."
                    ),
                    confirmation_keywords=[target.name, "overwrite"],
                    data={"path": str(target)},
                )
            backup_path = self.backup_manager.create_backup(target)
        else:
            backup_path = None

        self._atomic_write(target, content)
        record = ChangeRecord(
            action="overwrite" if backup_path else "create",
            path=str(target),
            backup_path=str(backup_path) if backup_path else None,
            summary=f"{'Overwrote' if backup_path else 'Created'} {target.name}",
        )
        self.changes.append(record)

        return ToolResult(
            success=True,
            message=f"{record.summary} at '{target}'.",
            data={"path": str(target), "backup_path": record.backup_path},
        )

    def edit_code_file(
        self,
        path: str,
        target_text: str,
        replacement_text: str,
        summary: str = "",
    ) -> ToolResult:
        """Replace an exact snippet in an existing file atomically with pre-edit backup."""
        try:
            target = self.workspace_manager.validate_workspace_path(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.is_file():
            return ToolResult(success=False, message=f"File not found: '{target}'.")

        if not target_text:
            return ToolResult(success=False, message="target_text cannot be empty.")

        original = target.read_text(encoding="utf-8")
        if target_text not in original:
            return ToolResult(
                success=False,
                message=f"Target snippet not found in '{target.name}'. No changes made.",
            )

        backup_path = self.backup_manager.create_backup(target)
        updated = original.replace(target_text, replacement_text, 1)
        self._atomic_write(target, updated)

        note = summary.strip() or f"Edited {target.name}"
        record = ChangeRecord(
            action="edit",
            path=str(target),
            backup_path=str(backup_path) if backup_path else None,
            summary=note,
        )
        self.changes.append(record)

        return ToolResult(
            success=True,
            message=f"Edited '{target.name}' (backup saved to '{backup_path}').",
            data={"path": str(target), "backup_path": record.backup_path, "summary": note},
        )

    def get_change_summary(self) -> ToolResult:
        """Return a summary of all code changes performed in this session."""
        items = [
            {
                "action": c.action,
                "path": c.path,
                "backup_path": c.backup_path,
                "summary": c.summary,
            }
            for c in self.changes
        ]
        return ToolResult(
            success=True,
            message=f"{len(items)} coding change(s) recorded.",
            data={"changes": items},
        )

    def delete_code_file(self, path: str, confirmed: bool = False) -> ToolResult:
        """Move a workspace code file to the Recycle Bin after backup and confirmation."""
        try:
            target = self.workspace_manager.validate_workspace_path(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.is_file():
            return ToolResult(success=False, message=f"File not found: '{target}'.")

        if not confirmed:
            return ToolResult(
                success=False,
                message=f"Confirmation required to delete '{target.name}'.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"Are you sure you want me to delete {target.name}? "
                    f"Say 'Yes, delete {target.name}' to confirm."
                ),
                confirmation_keywords=[target.name, "delete"],
                data={"path": str(target)},
            )

        backup_path = self.backup_manager.create_backup(target)
        send2trash(str(target))
        record = ChangeRecord(
            action="delete",
            path=str(target),
            backup_path=str(backup_path) if backup_path else None,
            summary=f"Deleted {target.name} to Recycle Bin",
        )
        self.changes.append(record)
        return ToolResult(
            success=True,
            message=f"Moved '{target.name}' to Recycle Bin (backup: '{backup_path}').",
            data={"path": str(target), "backup_path": record.backup_path},
        )

    def restore_code_backup(self, backup_path: str, target_path: str, confirmed: bool = False) -> ToolResult:
        """Restore a backup file atomically over an authorized workspace target."""
        try:
            target = self.workspace_manager.validate_workspace_path(target_path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        bpath = Path(backup_path)
        if not bpath.is_absolute():
            bpath = self.backup_manager.backup_dir / bpath
        if not bpath.is_file():
            return ToolResult(success=False, message=f"Backup file not found: '{bpath}'.")

        if not confirmed:
            return ToolResult(
                success=False,
                message=f"Confirmation required to restore backup onto '{target.name}'.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"Are you sure you want to restore backup onto {target.name}? "
                    f"Say 'Yes, restore {target.name}' to confirm."
                ),
                confirmation_keywords=[target.name, "restore"],
            )

        self.backup_manager.restore_backup(bpath, target)
        record = ChangeRecord(
            action="restore",
            path=str(target),
            backup_path=str(bpath),
            summary=f"Restored {target.name} from backup",
        )
        self.changes.append(record)
        return ToolResult(
            success=True,
            message=f"Restored '{target.name}' from '{bpath.name}'.",
            data={"path": str(target), "backup_path": str(bpath)},
        )

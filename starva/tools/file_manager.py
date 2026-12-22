"""Secure local file and folder management for STARVA."""

from __future__ import annotations

import logging
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from send2trash import send2trash

from starva.safety.path_validator import PathValidationError, PathValidator
from starva.tools.tool_registry import ToolResult

logger = logging.getLogger(__name__)


class FileManager:
    """Performs allowlisted file and folder operations with Recycle Bin deletion."""

    def __init__(self, path_validator: Optional[PathValidator] = None) -> None:
        self.validator = path_validator or PathValidator()

    def _validate(self, path: str | Path, base_dir: Optional[str | Path] = None) -> Path:
        return self.validator.resolve_and_validate(path, base_dir=base_dir)

    def create_folder(self, folder_name: str, destination: str = "desktop") -> ToolResult:
        """Create a new folder inside an allowed directory."""
        clean_name = (folder_name or "").strip()
        if not clean_name or any(sep in clean_name for sep in ("/", "\\", "..")):
            return ToolResult(success=False, message=f"Invalid folder name: '{folder_name}'.")

        try:
            dest_dir = self._validate(destination)
            target = self._validate(clean_name, base_dir=dest_dir)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if target.exists():
            return ToolResult(
                success=True,
                message=f"Folder already exists at '{target}'.",
                data={"path": str(target), "already_exists": True},
            )

        target.mkdir(parents=True, exist_ok=True)
        return ToolResult(
            success=True,
            message=f"Created folder '{target.name}' at '{target.parent}'.",
            data={"path": str(target)},
        )

    def list_directory(self, path: str = "desktop") -> ToolResult:
        """List folders and files in an allowed directory."""
        try:
            target = self._validate(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.is_dir():
            return ToolResult(success=False, message=f"Directory not found: '{target}'.")

        folders: List[str] = []
        files: List[str] = []
        for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if entry.is_dir():
                folders.append(entry.name)
            else:
                files.append(entry.name)

        return ToolResult(
            success=True,
            message=f"Found {len(folders)} folder(s) and {len(files)} file(s) in '{target}'.",
            data={"path": str(target), "folders": folders[:50], "files": files[:50]},
        )

    def open_folder(self, path: str = "desktop") -> ToolResult:
        """Open an allowed folder in Windows File Explorer."""
        try:
            target = self._validate(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.is_dir():
            return ToolResult(success=False, message=f"Folder does not exist: '{target}'.")

        try:
            if sys.platform == "win32":
                os.startfile(str(target))  # type: ignore[attr-defined]
            return ToolResult(success=True, message=f"Opened folder '{target}'.", data={"path": str(target)})
        except OSError as e:
            return ToolResult(success=False, message=f"Failed to open folder: {e}")

    def create_file(
        self,
        file_name: str,
        content: str = "",
        destination: str = "desktop",
        overwrite: bool = False,
        confirmed: bool = False,
    ) -> ToolResult:
        """Create a text or Python file inside an allowed directory."""
        clean_name = (file_name or "").strip()
        if not clean_name or any(sep in clean_name for sep in ("/", "\\", "..")):
            return ToolResult(success=False, message=f"Invalid file name: '{file_name}'.")

        try:
            dest_dir = self._validate(destination)
            if not dest_dir.exists():
                return ToolResult(success=False, message=f"Destination directory does not exist: '{dest_dir}'.")
            target = self._validate(clean_name, base_dir=dest_dir)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if target.exists() and not (overwrite and confirmed):
            return ToolResult(
                success=False,
                message=f"File '{target.name}' already exists at '{target.parent}'.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"File '{target.name}' already exists. Do you want me to overwrite {target.name}? "
                    f"Say 'Yes, overwrite {target.name}' to confirm."
                ),
                confirmation_keywords=[target.name, "overwrite"],
                data={"path": str(target)},
            )

        target.write_text(content or "", encoding="utf-8")
        return ToolResult(
            success=True,
            message=f"Created file '{target.name}' at '{target.parent}'.",
            data={"path": str(target)},
        )

    def read_file(self, path: str, max_chars: int = 4000) -> ToolResult:
        """Read a plain text file inside an allowed directory."""
        try:
            target = self._validate(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.is_file():
            return ToolResult(success=False, message=f"File not found: '{target}'.")

        try:
            text = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return ToolResult(success=False, message=f"'{target.name}' is not a readable UTF-8 text file.")
        except OSError as e:
            return ToolResult(success=False, message=f"Failed to read '{target.name}': {e}")

        truncated = len(text) > max_chars
        excerpt = text[:max_chars]
        return ToolResult(
            success=True,
            message=f"Read '{target.name}' ({len(text)} chars).",
            data={"path": str(target), "content": excerpt, "truncated": truncated},
        )

    def rename_item(
        self,
        path: str,
        new_name: str,
        confirmed: bool = False,
    ) -> ToolResult:
        """Rename a file or folder within its parent directory."""
        clean_new = (new_name or "").strip()
        if not clean_new or any(sep in clean_new for sep in ("/", "\\", "..")):
            return ToolResult(success=False, message=f"Invalid new name: '{new_name}'.")

        try:
            src = self._validate(path)
            if not src.exists():
                return ToolResult(success=False, message=f"Item not found: '{src}'.")
            dst = self._validate(clean_new, base_dir=src.parent)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if dst.exists() and not confirmed:
            return ToolResult(
                success=False,
                message=f"Target '{dst.name}' already exists.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"'{dst.name}' already exists. Are you sure you want to overwrite {dst.name}? "
                    f"Say 'Yes, overwrite {dst.name}' to confirm."
                ),
                confirmation_keywords=[dst.name, "overwrite"],
            )

        src.rename(dst)
        return ToolResult(
            success=True,
            message=f"Renamed '{src.name}' to '{dst.name}'.",
            data={"old_path": str(src), "new_path": str(dst)},
        )

    def move_item(
        self,
        source_path: str,
        destination_dir: str,
        confirmed: bool = False,
    ) -> ToolResult:
        """Move a file or folder to another allowed directory."""
        try:
            src = self._validate(source_path)
            dst_dir = self._validate(destination_dir)
            if not src.exists():
                return ToolResult(success=False, message=f"Source not found: '{src}'.")
            if not dst_dir.is_dir():
                return ToolResult(success=False, message=f"Destination is not a directory: '{dst_dir}'.")
            dst = self._validate(src.name, base_dir=dst_dir)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if dst.exists() and not confirmed:
            return ToolResult(
                success=False,
                message=f"'{dst.name}' already exists in '{dst_dir}'.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"'{dst.name}' already exists in '{dst_dir}'. Do you want to replace {dst.name}? "
                    f"Say 'Yes, replace {dst.name}' to confirm."
                ),
                confirmation_keywords=[dst.name, "replace"],
            )

        shutil.move(str(src), str(dst))
        return ToolResult(
            success=True,
            message=f"Moved '{src.name}' to '{dst_dir}'.",
            data={"source": str(src), "destination": str(dst)},
        )

    def copy_file(
        self,
        source_path: str,
        destination_dir: str,
        confirmed: bool = False,
    ) -> ToolResult:
        """Copy a file to another allowed directory."""
        try:
            src = self._validate(source_path)
            dst_dir = self._validate(destination_dir)
            if not src.is_file():
                return ToolResult(success=False, message=f"Source file not found: '{src}'.")
            if not dst_dir.is_dir():
                return ToolResult(success=False, message=f"Destination is not a directory: '{dst_dir}'.")
            dst = self._validate(src.name, base_dir=dst_dir)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if dst.exists() and not confirmed:
            return ToolResult(
                success=False,
                message=f"'{dst.name}' already exists in '{dst_dir}'.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"'{dst.name}' already exists in '{dst_dir}'. Do you want to overwrite {dst.name}? "
                    f"Say 'Yes, overwrite {dst.name}' to confirm."
                ),
                confirmation_keywords=[dst.name, "overwrite"],
            )

        shutil.copy2(str(src), str(dst))
        return ToolResult(
            success=True,
            message=f"Copied '{src.name}' to '{dst_dir}'.",
            data={"source": str(src), "destination": str(dst)},
        )

    def open_file(self, path: str) -> ToolResult:
        """Open a file with its default Windows application."""
        try:
            target = self._validate(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.is_file():
            return ToolResult(success=False, message=f"File not found: '{target}'.")

        try:
            if sys.platform == "win32":
                os.startfile(str(target))  # type: ignore[attr-defined]
            return ToolResult(success=True, message=f"Opened '{target.name}'.", data={"path": str(target)})
        except OSError as e:
            return ToolResult(success=False, message=f"Failed to open '{target.name}': {e}")

    def delete_item(self, path: str, confirmed: bool = False) -> ToolResult:
        """Move a file or folder to the Windows Recycle Bin after explicit confirmation."""
        try:
            target = self._validate(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.exists():
            return ToolResult(success=False, message=f"Item not found: '{target}'.")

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

        try:
            send2trash(str(target))
            return ToolResult(
                success=True,
                message=f"Moved '{target.name}' to the Recycle Bin.",
                data={"path": str(target)},
            )
        except Exception as e:
            return ToolResult(success=False, message=f"Failed to delete '{target.name}': {e}")

    def search_files(
        self,
        query: str = "",
        directory: str = "downloads",
        extension: str = "",
        sort_by: str = "name",
        limit: int = 10,
    ) -> ToolResult:
        """Search for files by name, extension, or size inside an allowed directory."""
        try:
            root = self._validate(directory)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not root.is_dir():
            return ToolResult(success=False, message=f"Directory not found: '{root}'.")

        q = (query or "").strip().lower()
        ext = (extension or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = f".{ext}"

        matches: List[Dict[str, Any]] = []
        for item in root.rglob("*"):
            if not item.is_file():
                continue
            name_lower = item.name.lower()
            if q and q not in name_lower:
                continue
            if ext and item.suffix.lower() != ext:
                continue
            try:
                size_bytes = item.stat().st_size
            except OSError:
                size_bytes = 0
            matches.append({"name": item.name, "path": str(item), "size_bytes": size_bytes})
            if len(matches) >= 200:
                break

        if sort_by == "size":
            matches.sort(key=lambda m: m["size_bytes"], reverse=True)
        else:
            matches.sort(key=lambda m: m["name"].lower())

        top = matches[: max(1, min(limit, 50))]
        return ToolResult(
            success=True,
            message=f"Found {len(matches)} matching file(s) in '{root}'.",
            data={"directory": str(root), "total_matches": len(matches), "files": top},
        )

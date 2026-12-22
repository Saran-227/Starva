"""Read-only project tree and source code reader (never executes code)."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List

from starva.coding.workspace_manager import WorkspaceManager
from starva.safety.path_validator import PathValidationError
from starva.tools.tool_registry import ToolResult

SUPPORTED_CODE_EXTENSIONS = {
    ".py", ".cpp", ".cc", ".cxx", ".hpp", ".h", ".c",
    ".java", ".js", ".jsx", ".ts", ".tsx",
    ".html", ".htm", ".css", ".kt", ".kts",
    ".json", ".md", ".txt", ".toml", ".yaml", ".yml",
}

IGNORED_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".pytest_cache", "dist", "build"}


class CodeReader:
    """Safely inspects workspace directory trees and reads source code files."""

    def __init__(self, workspace_manager: WorkspaceManager, max_file_bytes: int = 524288) -> None:
        self.workspace_manager = workspace_manager
        self.max_file_bytes = max_file_bytes

    def inspect_workspace(self, path: str = ".", max_depth: int = 3) -> ToolResult:
        """Return a structured directory tree of an authorized workspace."""
        try:
            root = self.workspace_manager.validate_workspace_path(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not root.is_dir():
            return ToolResult(success=False, message=f"Workspace directory not found: '{root}'.")

        tree_lines: List[str] = []
        file_count = 0

        def _walk(current: Path, depth: int) -> None:
            nonlocal file_count
            if depth > max_depth or len(tree_lines) >= 200:
                return
            indent = "  " * depth
            try:
                entries = sorted(current.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except OSError:
                return
            for entry in entries:
                if entry.is_symlink() or entry.name in IGNORED_DIRS:
                    continue
                if entry.is_dir():
                    tree_lines.append(f"{indent}{entry.name}/")
                    _walk(entry, depth + 1)
                else:
                    tree_lines.append(f"{indent}{entry.name}")
                    file_count += 1

        tree_lines.append(f"{root.name}/")
        _walk(root, 1)

        return ToolResult(
            success=True,
            message=f"Inspected workspace '{root.name}' ({file_count} files shown).",
            data={"root": str(root), "tree": "\n".join(tree_lines)},
        )

    def read_code_file(self, path: str) -> ToolResult:
        """Read a supported source file inside an authorized workspace."""
        try:
            target = self.workspace_manager.validate_workspace_path(path)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if not target.is_file():
            return ToolResult(success=False, message=f"File not found: '{target}'.")

        if target.suffix.lower() not in SUPPORTED_CODE_EXTENSIONS:
            return ToolResult(
                success=False,
                message=f"Unsupported code file extension '{target.suffix}'.",
            )

        size = target.stat().st_size
        if size > self.max_file_bytes:
            return ToolResult(
                success=False,
                message=f"File '{target.name}' ({size} bytes) exceeds max limit ({self.max_file_bytes} bytes).",
            )

        try:
            content = target.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return ToolResult(success=False, message=f"'{target.name}' is not valid UTF-8 text.")

        return ToolResult(
            success=True,
            message=f"Read '{target.name}' ({len(content.splitlines())} lines).",
            data={"path": str(target), "content": content},
        )

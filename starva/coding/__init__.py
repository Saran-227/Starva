"""STARVA Autonomous Coding Agent Module (Phase 4)."""

from starva.coding.backup_manager import BackupManager
from starva.coding.code_editor import CodeEditor
from starva.coding.code_reader import CodeReader, SUPPORTED_CODE_EXTENSIONS
from starva.coding.coding_agent import CodingAgent, register_coding_tools
from starva.coding.workspace_manager import WorkspaceManager

__all__ = [
    "BackupManager",
    "CodeEditor",
    "CodeReader",
    "CodingAgent",
    "SUPPORTED_CODE_EXTENSIONS",
    "WorkspaceManager",
    "register_coding_tools",
]

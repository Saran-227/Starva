"""Registers controlled coding-agent tools into ToolRegistry."""

from __future__ import annotations

from starva.coding.backup_manager import BackupManager
from starva.coding.code_editor import CodeEditor
from starva.coding.code_reader import CodeReader
from starva.coding.workspace_manager import WorkspaceManager
from starva.config import CodingConfig
from starva.safety.permissions import PermissionLevel
from starva.tools.tool_registry import ToolDefinition, ToolRegistry


class CodingAgent:
    """Facade combining workspace inspection, code reading, and atomic code editing."""

    def __init__(self, config: CodingConfig) -> None:
        self.workspace_manager = WorkspaceManager(config.authorized_workspaces or None)
        self.backup_manager = BackupManager(config.backup_dir)
        self.reader = CodeReader(self.workspace_manager, max_file_bytes=config.max_file_bytes)
        self.editor = CodeEditor(self.workspace_manager, self.backup_manager)


def register_coding_tools(registry: ToolRegistry, config: CodingConfig) -> CodingAgent:
    """Register coding inspection and editing tools into `registry`."""
    agent = CodingAgent(config)

    registry.register(ToolDefinition(
        name="inspect_workspace",
        description="Inspect the directory tree of an authorized coding workspace.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Workspace relative or absolute path."},
                "max_depth": {"type": "integer", "description": "Maximum tree depth."},
            },
            "required": [],
        },
        permission_level=PermissionLevel.LOW,
        handler=agent.reader.inspect_workspace,
    ))

    registry.register(ToolDefinition(
        name="read_code_file",
        description="Read a source code file inside an authorized workspace.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Path to code file."}},
            "required": ["path"],
        },
        permission_level=PermissionLevel.LOW,
        handler=agent.reader.read_code_file,
    ))

    registry.register(ToolDefinition(
        name="create_code_file",
        description="Create a new source code file atomically inside an authorized workspace.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Target file path."},
                "content": {"type": "string", "description": "Source code content."},
                "overwrite": {"type": "boolean", "description": "Must be confirmed if file exists."},
            },
            "required": ["path", "content"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=agent.editor.create_code_file,
    ))

    registry.register(ToolDefinition(
        name="edit_code_file",
        description="Edit an existing source code file atomically after creating a backup.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Target file path."},
                "target_text": {"type": "string", "description": "Exact existing snippet to replace."},
                "replacement_text": {"type": "string", "description": "New snippet."},
                "summary": {"type": "string", "description": "Short explanation of the change."},
            },
            "required": ["path", "target_text", "replacement_text"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=agent.editor.edit_code_file,
    ))

    registry.register(ToolDefinition(
        name="get_change_summary",
        description="Get a summary of all code files created or edited in this task.",
        parameters={"type": "object", "properties": {}, "required": []},
        permission_level=PermissionLevel.LOW,
        handler=agent.editor.get_change_summary,
    ))

    registry.register(ToolDefinition(
        name="delete_code_file",
        description="Move a code file in an authorized workspace to the Recycle Bin after backup and confirmation.",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string", "description": "Path to file to delete."}},
            "required": ["path"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=agent.editor.delete_code_file,
    ))

    registry.register(ToolDefinition(
        name="restore_code_backup",
        description="Restore a code file from a backup snapshot (requires confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "backup_path": {"type": "string", "description": "Path or filename of the backup."},
                "target_path": {"type": "string", "description": "Target workspace file path."},
            },
            "required": ["backup_path", "target_path"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=agent.editor.restore_code_backup,
    ))

    return agent

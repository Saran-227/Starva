"""Registers all Phase 3 Windows desktop and local file tools into a ToolRegistry."""

from __future__ import annotations

from starva.config import DesktopConfig
from starva.safety.path_validator import PathValidator
from starva.safety.permissions import PermissionLevel
from starva.tools.application_control import ApplicationControl
from starva.tools.file_manager import FileManager
from starva.tools.keyboard_control import KeyboardControl
from starva.tools.mouse_control import MouseControl
from starva.tools.process_manager import ProcessManager
from starva.tools.screenshot import ScreenshotTool
from starva.tools.tool_registry import ToolDefinition, ToolRegistry


def build_desktop_tool_registry(config: DesktopConfig) -> ToolRegistry:
    """Create and populate a ToolRegistry with all Phase 3 desktop/file tools."""
    registry = ToolRegistry()
    path_validator = PathValidator(config.allowed_directories or None)
    process_mgr = ProcessManager()
    app_ctrl = ApplicationControl(
        aliases=config.application_aliases,
        custom_paths=config.custom_application_paths,
        process_manager=process_mgr,
    )
    kbd = KeyboardControl(
        max_type_length=config.max_type_length,
        failsafe=config.mouse_failsafe,
    )
    mouse = MouseControl(
        move_duration=config.mouse_move_duration,
        failsafe=config.mouse_failsafe,
        max_scroll_amount=config.max_scroll_amount,
    )
    files = FileManager(path_validator=path_validator)
    screenshot = ScreenshotTool(
        screenshot_dir=config.screenshot_dir,
        path_validator=path_validator,
    )

    # 1. Application control
    registry.register(ToolDefinition(
        name="open_application",
        description="Open a Windows application by name or alias (e.g. vscode, chrome, notepad, calculator, explorer, settings, taskmgr, powershell, cmd, spotify).",
        parameters={
            "type": "object",
            "properties": {
                "application_name": {"type": "string", "description": "Name or alias of the application to open."},
            },
            "required": ["application_name"],
        },
        permission_level=PermissionLevel.LOW,
        handler=app_ctrl.open_application,
    ))

    registry.register(ToolDefinition(
        name="close_application",
        description="Close a validated running Windows application by name or alias.",
        parameters={
            "type": "object",
            "properties": {
                "application_name": {"type": "string", "description": "Name or alias of the application to close."},
                "force": {"type": "boolean", "description": "Whether to force-close the application."},
            },
            "required": ["application_name"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=app_ctrl.close_application,
    ))

    # 2. File & Folder management
    registry.register(ToolDefinition(
        name="create_folder",
        description="Create a new folder inside an allowed directory (desktop, documents, downloads, starva).",
        parameters={
            "type": "object",
            "properties": {
                "folder_name": {"type": "string", "description": "Name of the folder to create."},
                "destination": {"type": "string", "description": "Parent directory (e.g. 'desktop', 'documents', 'downloads', 'starva')."},
            },
            "required": ["folder_name"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=files.create_folder,
    ))

    registry.register(ToolDefinition(
        name="list_directory",
        description="List folders and files inside an allowed directory.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Directory path or shortcut ('desktop', 'downloads', 'documents', 'starva')."},
            },
            "required": ["path"],
        },
        permission_level=PermissionLevel.LOW,
        handler=files.list_directory,
    ))

    registry.register(ToolDefinition(
        name="open_folder",
        description="Open an allowed folder in Windows File Explorer.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Folder path or shortcut to open."},
            },
            "required": ["path"],
        },
        permission_level=PermissionLevel.LOW,
        handler=files.open_folder,
    ))

    registry.register(ToolDefinition(
        name="create_file",
        description="Create a text or Python file in an allowed directory.",
        parameters={
            "type": "object",
            "properties": {
                "file_name": {"type": "string", "description": "File name including extension (e.g. hello.py, notes.txt)."},
                "content": {"type": "string", "description": "Initial text content of the file."},
                "destination": {"type": "string", "description": "Destination folder (e.g. 'desktop/AI Projects', 'starva')."},
                "overwrite": {"type": "boolean", "description": "Set true only if user explicitly requested overwriting."},
            },
            "required": ["file_name"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=files.create_file,
    ))

    registry.register(ToolDefinition(
        name="read_file",
        description="Read the contents of a text file in an allowed directory.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the text file."},
            },
            "required": ["path"],
        },
        permission_level=PermissionLevel.LOW,
        handler=files.read_file,
    ))

    registry.register(ToolDefinition(
        name="rename_item",
        description="Rename a file or folder inside an allowed directory.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the existing file or folder."},
                "new_name": {"type": "string", "description": "New name (filename only, no directory separators)."},
            },
            "required": ["path", "new_name"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=files.rename_item,
    ))

    registry.register(ToolDefinition(
        name="move_item",
        description="Move a file or folder to another allowed directory.",
        parameters={
            "type": "object",
            "properties": {
                "source_path": {"type": "string", "description": "Path of the item to move."},
                "destination_dir": {"type": "string", "description": "Target directory."},
            },
            "required": ["source_path", "destination_dir"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=files.move_item,
    ))

    registry.register(ToolDefinition(
        name="copy_file",
        description="Copy a file to another allowed directory.",
        parameters={
            "type": "object",
            "properties": {
                "source_path": {"type": "string", "description": "Path of the file to copy."},
                "destination_dir": {"type": "string", "description": "Target directory."},
            },
            "required": ["source_path", "destination_dir"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=files.copy_file,
    ))

    registry.register(ToolDefinition(
        name="open_file",
        description="Open a file with its default Windows application.",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to the file."},
            },
            "required": ["path"],
        },
        permission_level=PermissionLevel.LOW,
        handler=files.open_file,
    ))

    registry.register(ToolDefinition(
        name="delete_item",
        description="Move a file or folder to the Windows Recycle Bin (requires explicit confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path of the file or folder to delete."},
            },
            "required": ["path"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=files.delete_item,
    ))

    registry.register(ToolDefinition(
        name="search_files",
        description="Search for files by name, extension, or largest size inside an allowed directory.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Substring to match in filenames."},
                "directory": {"type": "string", "description": "Directory to search ('downloads', 'desktop', 'documents', 'starva')."},
                "extension": {"type": "string", "description": "File extension filter (e.g. '.py', '.txt')."},
                "sort_by": {"type": "string", "description": "'name' or 'size'."},
                "limit": {"type": "integer", "description": "Maximum number of results."},
            },
            "required": [],
        },
        permission_level=PermissionLevel.LOW,
        handler=files.search_files,
    ))

    # 3. Keyboard & Mouse control
    registry.register(ToolDefinition(
        name="type_text",
        description="Type text into the currently focused Windows application.",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "Text to type."},
                "press_enter": {"type": "boolean", "description": "Whether to press Enter after typing."},
            },
            "required": ["text"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=kbd.type_text,
    ))

    registry.register(ToolDefinition(
        name="press_key",
        description="Press a single keyboard key (e.g. enter, escape, tab, up, down, left, right).",
        parameters={
            "type": "object",
            "properties": {
                "key": {"type": "string", "description": "Key name."},
            },
            "required": ["key"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=kbd.press_key,
    ))

    registry.register(ToolDefinition(
        name="keyboard_shortcut",
        description="Press a keyboard shortcut combination (e.g. ['ctrl', 'c'], ['ctrl', 'v'], ['alt', 'tab'], ['win', 'down']).",
        parameters={
            "type": "object",
            "properties": {
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "List of keys in the shortcut.",
                },
            },
            "required": ["keys"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=kbd.hotkey,
    ))

    registry.register(ToolDefinition(
        name="mouse_move",
        description="Move the mouse cursor to screen coordinates (x, y).",
        parameters={
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "X pixel coordinate."},
                "y": {"type": "integer", "description": "Y pixel coordinate."},
            },
            "required": ["x", "y"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=mouse.move,
    ))

    registry.register(ToolDefinition(
        name="mouse_click",
        description="Perform a mouse click (left, right, middle, single or double).",
        parameters={
            "type": "object",
            "properties": {
                "x": {"type": "integer", "description": "Optional X coordinate."},
                "y": {"type": "integer", "description": "Optional Y coordinate."},
                "button": {"type": "string", "description": "'left', 'right', or 'middle'."},
                "clicks": {"type": "integer", "description": "1 for single click, 2 for double click."},
            },
            "required": [],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=mouse.click,
    ))

    registry.register(ToolDefinition(
        name="mouse_scroll",
        description="Scroll vertically (positive = up, negative = down).",
        parameters={
            "type": "object",
            "properties": {
                "amount": {"type": "integer", "description": "Scroll amount."},
            },
            "required": ["amount"],
        },
        permission_level=PermissionLevel.MODERATE,
        handler=mouse.scroll,
    ))

    # 4. Screenshot
    registry.register(ToolDefinition(
        name="take_screenshot",
        description="Take a screenshot of the screen and save it to the configured screenshot directory.",
        parameters={
            "type": "object",
            "properties": {
                "destination": {"type": "string", "description": "Optional allowed directory override."},
            },
            "required": [],
        },
        permission_level=PermissionLevel.LOW,
        handler=screenshot.take_screenshot,
    ))

    return registry

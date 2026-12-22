"""Windows application discovery, launch, and alias resolution for STARVA."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from starva.tools.process_manager import ProcessManager
from starva.tools.tool_registry import ToolResult

logger = logging.getLogger(__name__)

# Built-in Windows executables, URI schemes, and validated web app URLs
BUILTIN_LAUNCH_TARGETS: Dict[str, List[str]] = {
    "notepad": ["notepad.exe"],
    "calculator": ["calc.exe"],
    "explorer": ["explorer.exe"],
    "settings": ["ms-settings:"],
    "taskmgr": ["taskmgr.exe"],
    "powershell": ["powershell.exe"],
    "cmd": ["cmd.exe"],
    "windows_terminal": ["wt.exe"],
    "vscode": ["code.cmd", "code", "Code.exe"],
    "chrome": ["chrome.exe"],
    "microsoft_edge": ["msedge.exe"],
    "spotify": ["Spotify.exe"],
    "android_studio": ["studio64.exe"],
    "pycharm": ["pycharm64.exe"],
    "linkedin": ["https://www.linkedin.com"],
}


def _common_windows_install_paths() -> Dict[str, List[Path]]:
    """Return common Windows installation paths and App Execution Aliases."""
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    roaming_app = Path(os.environ.get("APPDATA", ""))
    prog_files = Path(os.environ.get("PROGRAMFILES", "C:/Program Files"))
    prog_files_x86 = Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)"))
    win_apps = local_app / "Microsoft" / "WindowsApps"

    return {
        "vscode": [
            local_app / "Programs" / "Microsoft VS Code" / "Code.exe",
            prog_files / "Microsoft VS Code" / "Code.exe",
        ],
        "chrome": [
            prog_files / "Google" / "Chrome" / "Application" / "chrome.exe",
            prog_files_x86 / "Google" / "Chrome" / "Application" / "chrome.exe",
            local_app / "Google" / "Chrome" / "Application" / "chrome.exe",
        ],
        "microsoft_edge": [
            prog_files_x86 / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            prog_files / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            local_app / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        ],
        "windows_terminal": [
            win_apps / "wt.exe",
        ],
        "spotify": [
            win_apps / "Spotify.exe",
            roaming_app / "Spotify" / "Spotify.exe",
        ],
        "android_studio": [
            prog_files / "Android" / "Android Studio" / "bin" / "studio64.exe",
        ],
        "pycharm": [
            prog_files / "JetBrains" / "PyCharm" / "bin" / "pycharm64.exe",
            prog_files / "JetBrains" / "PyCharm Community Edition" / "bin" / "pycharm64.exe",
        ],
    }


def _lookup_windows_registry_app_path(exe_name: str) -> Optional[str]:
    """Check HKLM and HKCU Windows App Paths registry for `exe_name`."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
    except ImportError:
        return None

    subkey = rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, subkey) as key:
                val, _ = winreg.QueryValueEx(key, "")
                if val:
                    cleaned = str(val).strip().strip('"')
                    if Path(cleaned).is_file():
                        return cleaned
        except OSError:
            continue
    return None


def _lookup_start_menu_shortcut(search_names: List[str]) -> Optional[str]:
    """Search Windows Start Menu .lnk shortcuts matching any name in `search_names`."""
    if sys.platform != "win32":
        return None

    roots = [
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    targets = [n.lower() for n in search_names if n]

    for root in roots:
        if not root.is_dir():
            continue
        try:
            for lnk in root.rglob("*.lnk"):
                stem = lnk.stem.lower()
                if any(t == stem or t in stem for t in targets):
                    return str(lnk)
        except OSError:
            continue
    return None


class ApplicationControl:
    """Safely resolves aliases, locates installed Windows apps, and launches/closes them."""

    def __init__(
        self,
        aliases: Optional[Dict[str, List[str]]] = None,
        custom_paths: Optional[Dict[str, str]] = None,
        process_manager: Optional[ProcessManager] = None,
    ) -> None:
        self.aliases = aliases or {}
        self.custom_paths = custom_paths or {}
        self.process_manager = process_manager or ProcessManager()

    def resolve_alias(self, name: str) -> Optional[str]:
        """Resolve a user-supplied app name or alias to a canonical application_id."""
        query = (name or "").strip().lower()
        if not query:
            return None

        if query in self.aliases or query in BUILTIN_LAUNCH_TARGETS or query in self.custom_paths:
            return query

        for app_id, alias_list in self.aliases.items():
            if query == app_id.lower() or query in [a.lower() for a in alias_list]:
                return app_id

        return None

    def find_executable(self, app_id: str) -> Optional[str]:
        """Resolve an executable path, Start Menu shortcut, or URI for a validated app_id."""
        key = app_id.lower()

        # 1. User-configured custom path
        custom = self.custom_paths.get(key)
        if custom:
            custom_path = Path(custom).expanduser()
            if custom_path.is_file():
                return str(custom_path)
            return None

        # 2. Windows URI schemes (ms-settings:) or validated web app URLs (https://...)
        targets = BUILTIN_LAUNCH_TARGETS.get(key, [])
        for target in targets:
            if target.endswith(":") or target.startswith("https://"):
                return target

        # 3. System PATH & App Execution Aliases via shutil.which
        for target in targets:
            found = shutil.which(target)
            if found:
                return found

        # 4. Windows Registry App Paths
        for target in targets:
            if target.lower().endswith(".exe"):
                reg_path = _lookup_windows_registry_app_path(target)
                if reg_path:
                    return reg_path

        # 5. Common Windows installation directories & WindowsApps execution aliases
        for candidate in _common_windows_install_paths().get(key, []):
            try:
                if candidate.is_file():
                    return str(candidate)
            except OSError:
                continue

        # 6. Windows Start Menu shortcuts (.lnk)
        shortcut_names = [key.replace("_", " ")] + list(self.aliases.get(key, []))
        lnk_path = _lookup_start_menu_shortcut(shortcut_names)
        if lnk_path:
            return lnk_path

        return None

    def open_application(self, application_name: str) -> ToolResult:
        """Launch a validated Windows application safely."""
        app_id = self.resolve_alias(application_name)
        if not app_id:
            return ToolResult(
                success=False,
                message=f"Unknown application '{application_name}'. It is not in the configured application registry.",
            )

        # Avoid launching duplicate instances for single-instance apps
        single_instance_apps = {"spotify", "settings", "taskmgr", "calculator"}
        if app_id in single_instance_apps:
            running_pids = self.process_manager.find_running_pids(app_id)
            if running_pids:
                return ToolResult(
                    success=True,
                    message=f"'{app_id}' is already running (PID {running_pids[0]}).",
                    data={"application_id": app_id, "already_running": True, "pids": running_pids},
                )

        target = self.find_executable(app_id)
        if not target:
            return ToolResult(
                success=False,
                message=f"Application '{app_id}' does not appear to be installed or its path is not configured.",
                data={"application_id": app_id},
            )

        try:
            if target.endswith(":") or target.startswith("https://") or target.lower().endswith(".lnk"):
                if sys.platform == "win32":
                    os.startfile(target)  # type: ignore[attr-defined]
                else:
                    return ToolResult(success=False, message="URI/shortcut launch is only supported on Windows.")
            else:
                creationflags = subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
                subprocess.Popen(
                    [target],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=creationflags,
                )
        except OSError as e:
            logger.error("Failed to launch '%s' (%s): %s", app_id, target, e)
            return ToolResult(
                success=False,
                message=f"Failed to launch '{app_id}': {e}",
                data={"application_id": app_id, "target": target},
            )

        logger.info("Launched application '%s' via '%s'.", app_id, target)
        return ToolResult(
            success=True,
            message=f"Opened {app_id}.",
            data={"application_id": app_id, "target": target},
        )

    def close_application(
        self,
        application_name: str,
        force: bool = False,
        confirmed: bool = False,
    ) -> ToolResult:
        """Close a validated Windows application safely."""
        app_id = self.resolve_alias(application_name)
        if not app_id:
            return ToolResult(
                success=False,
                message=f"Unknown application '{application_name}'. Cannot close unvalidated processes.",
            )
        return self.process_manager.close_application(app_id, force=force, confirmed=confirmed)

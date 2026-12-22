"""Safe Windows process inspection and termination for validated applications."""

from __future__ import annotations

import logging
from typing import Dict, List

import psutil

from starva.tools.tool_registry import ToolResult

logger = logging.getLogger(__name__)

# Validated mapping from canonical application_id -> Windows process image names
VALIDATED_PROCESS_NAMES: Dict[str, List[str]] = {
    "vscode": ["code.exe"],
    "chrome": ["chrome.exe"],
    "microsoft_edge": ["msedge.exe"],
    "windows_terminal": ["windowsterminal.exe", "wt.exe"],
    "notepad": ["notepad.exe"],
    "calculator": ["calculatorapp.exe", "calc.exe"],
    "explorer": ["explorer.exe"],
    "settings": ["systemsettings.exe"],
    "taskmgr": ["taskmgr.exe"],
    "powershell": ["powershell.exe", "pwsh.exe"],
    "cmd": ["cmd.exe"],
    "spotify": ["spotify.exe"],
    "android_studio": ["studio64.exe", "studio.exe"],
    "pycharm": ["pycharm64.exe", "pycharm.exe"],
}

# Apps that commonly hold unsaved user work and should ask before force-closing
UNSAVED_WORK_APPS = {"notepad", "vscode", "pycharm", "android_studio", "chrome", "microsoft_edge"}


class ProcessManager:
    """Safely inspects and closes validated Windows application processes."""

    def __init__(self, process_map: Dict[str, List[str]] | None = None) -> None:
        self.process_map = process_map or dict(VALIDATED_PROCESS_NAMES)

    def is_known_app(self, app_id: str) -> bool:
        return app_id.lower() in self.process_map

    def find_running_pids(self, app_id: str) -> List[int]:
        """Return PIDs matching a validated application_id."""
        key = app_id.lower()
        targets = {name.lower() for name in self.process_map.get(key, [])}
        if not targets:
            return []

        pids: List[int] = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = (proc.info.get("name") or "").lower()
                if pname in targets:
                    pids.append(int(proc.info["pid"]))
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return pids

    def close_application(
        self,
        app_id: str,
        force: bool = False,
        confirmed: bool = False,
    ) -> ToolResult:
        """Close a validated application safely.

        Never terminates arbitrary process names. Asks for confirmation before
        force-closing or closing applications that may contain unsaved work.
        """
        key = app_id.lower().strip()
        if key not in self.process_map:
            return ToolResult(
                success=False,
                message=f"Cannot close '{app_id}': only validated applications are permitted.",
            )

        if key == "explorer":
            return ToolResult(
                success=False,
                message="Closing Windows File Explorer shell is restricted for system stability.",
            )

        pids = self.find_running_pids(key)
        if not pids:
            return ToolResult(
                success=False,
                message=f"'{key}' is not currently running.",
                data={"application_id": key, "pids": []},
            )

        if (force or key in UNSAVED_WORK_APPS) and not confirmed:
            return ToolResult(
                success=False,
                message=f"Confirmation required before closing '{key}'.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"'{key}' may have unsaved work. Are you sure you want me to close {key}? "
                    f"Say 'Yes, close {key}' to confirm."
                ),
                confirmation_keywords=[key, "close"],
                data={"application_id": key, "pids": pids},
            )

        closed_pids: List[int] = []
        for pid in pids:
            try:
                proc = psutil.Process(pid)
                if force:
                    proc.kill()
                else:
                    proc.terminate()
                closed_pids.append(pid)
            except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
                logger.warning("Could not terminate PID %d (%s): %s", pid, key, e)

        if not closed_pids:
            return ToolResult(
                success=False,
                message=f"Failed to close '{key}' (access denied or already exited).",
            )

        return ToolResult(
            success=True,
            message=f"Closed '{key}' ({len(closed_pids)} process(es)).",
            data={"application_id": key, "closed_pids": closed_pids},
        )

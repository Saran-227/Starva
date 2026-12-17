"""State management and logging configuration for STARVA."""

from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
import os
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Optional
import psutil

# Base directory
BASE_DIR = Path(__file__).resolve().parent.parent


class AgentStatus(str, Enum):
    """Lifecycle states of the STARVA agent."""
    STOPPED = "STOPPED"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    IDLE = "IDLE"
    PROCESSING = "PROCESSING"
    ERROR = "ERROR"


def setup_logging(
    log_file: str | Path = "logs/starva.log",
    level: str = "INFO",
    max_bytes: int = 10485760,
    backup_count: int = 5,
    console: bool = False,
) -> logging.Logger:
    """Configure and return the root logger with rotating file handler.
    
    Args:
        log_file: Relative or absolute path to the log file.
        level: Logging level (e.g. INFO, DEBUG).
        max_bytes: Maximum size of each log file before rotation.
        backup_count: Number of rotated backup files to retain.
        console: Whether to also attach a console stream handler.
        
    Returns:
        logging.Logger: The configured root logger.
    """
    log_path = Path(log_file)
    if not log_path.is_absolute():
        log_path = BASE_DIR / log_path

    log_path.parent.mkdir(parents=True, exist_ok=True)

    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    # Avoid adding duplicate handlers on multiple invocations
    root_logger.handlers.clear()

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        filename=str(log_path),
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(numeric_level)
    root_logger.addHandler(file_handler)

    if console:
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.setLevel(numeric_level)
        root_logger.addHandler(console_handler)

    return root_logger


class StateManager:
    """Manages process IDs and runtime state serialization."""

    def __init__(
        self,
        state_file: str | Path = "data/state.json",
        pid_file: str | Path = "data/starva.pid",
    ) -> None:
        self.state_path = Path(state_file)
        if not self.state_path.is_absolute():
            self.state_path = BASE_DIR / self.state_path

        self.pid_path = Path(pid_file)
        if not self.pid_path.is_absolute():
            self.pid_path = BASE_DIR / self.pid_path

        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.pid_path.parent.mkdir(parents=True, exist_ok=True)

    def write_pid(self, pid: int) -> None:
        """Write process PID to PID file."""
        self.pid_path.write_text(str(pid), encoding="utf-8")

    def read_pid(self) -> Optional[int]:
        """Read process PID from PID file if it exists."""
        if not self.pid_path.exists():
            return None
        try:
            content = self.pid_path.read_text(encoding="utf-8").strip()
            return int(content) if content else None
        except (ValueError, OSError):
            return None

    def remove_pid(self) -> None:
        """Remove the PID file safely."""
        try:
            if self.pid_path.exists():
                self.pid_path.unlink()
        except OSError:
            pass

    def is_process_running(self, pid: Optional[int] = None) -> bool:
        """Check if a process with given PID is running.
        
        If pid is None, reads from PID file.
        """
        target_pid = pid if pid is not None else self.read_pid()
        if target_pid is None:
            return False

        try:
            proc = psutil.Process(target_pid)
            if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
                return False
            # Check if it is a python process
            try:
                name = proc.name().lower()
                cmdline = " ".join(proc.cmdline()).lower()
                is_python = "python" in name or "starva" in cmdline
                return is_python
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False

    def save_state(
        self,
        status: AgentStatus,
        pid: Optional[int] = None,
        model: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Save runtime state to data/state.json."""
        current_time = logging.time.strftime("%Y-%m-%d %H:%M:%S")
        state_data: Dict[str, Any] = {
            "status": status.value,
            "pid": pid,
            "model": model,
            "updated_at": current_time,
            "details": details or {},
        }
        try:
            self.state_path.write_text(json.dumps(state_data, indent=2), encoding="utf-8")
        except OSError as e:
            logging.getLogger(__name__).error("Failed to write state file: %s", e)
        return state_data

    def load_state(self) -> Dict[str, Any]:
        """Load state data from state file or return empty fallback."""
        if not self.state_path.exists():
            return {"status": AgentStatus.STOPPED.value, "pid": None, "model": None}
        try:
            content = self.state_path.read_text(encoding="utf-8")
            return json.loads(content)
        except (json.JSONDecodeError, OSError):
            return {"status": AgentStatus.STOPPED.value, "pid": None, "model": None}

    def cleanup(self) -> None:
        """Clean up PID file and update state to STOPPED."""
        self.remove_pid()
        self.save_state(status=AgentStatus.STOPPED, pid=None)


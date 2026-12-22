"""Backup manager creating timestamped snapshots before any code edit."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from typing import Optional

from starva.safety.path_validator import BASE_DIR


class BackupManager:
    """Creates and restores file backups before code modifications."""

    def __init__(self, backup_dir: str | Path = "data/backups") -> None:
        raw = Path(backup_dir)
        self.backup_dir = raw if raw.is_absolute() else (BASE_DIR / raw)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def create_backup(self, target_file: Path) -> Optional[Path]:
        """Copy `target_file` to a timestamped backup file if it exists."""
        if not target_file.is_file():
            return None

        timestamp = time.strftime("%Y%m%d_%H%M%S")
        safe_name = f"{target_file.stem}_{timestamp}_{os.getpid()}{target_file.suffix}.bak"
        backup_path = self.backup_dir / safe_name
        shutil.copy2(str(target_file), str(backup_path))
        return backup_path

    @staticmethod
    def restore_backup(backup_path: Path, target_file: Path) -> Path:
        """Restore a backup file atomically over `target_file`."""
        if not backup_path.is_file():
            raise FileNotFoundError(f"Backup file not found: '{backup_path}'")
        tmp_path = target_file.with_name(f".restore_{target_file.name}.tmp")
        shutil.copy2(str(backup_path), str(tmp_path))
        os.replace(str(tmp_path), str(target_file))
        return target_file

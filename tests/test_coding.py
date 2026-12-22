"""Unit tests for Autonomous Coding Agent, Workspace, and Atomic Backups (Module C)."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from starva.coding.backup_manager import BackupManager
from starva.coding.code_editor import CodeEditor
from starva.coding.code_reader import CodeReader
from starva.coding.workspace_manager import WorkspaceManager
from starva.safety.path_validator import PathValidationError


class TestWorkspaceSecurity:
    """Tests for strict workspace bounds, traversal, and symlink escapes."""

    def test_default_workspace_does_not_authorize_desktop_or_downloads(self):
        wm = WorkspaceManager()
        desktop = Path.home() / "Desktop" / "outside.py"
        downloads = Path.home() / "Downloads" / "outside.py"
        with pytest.raises(PathValidationError):
            wm.validate_workspace_path(desktop)
        with pytest.raises(PathValidationError):
            wm.validate_workspace_path(downloads)

    def test_rejects_traversal_and_symlink_escape(self, tmp_path):
        ws = tmp_path / "project"
        ws.mkdir()
        wm = WorkspaceManager([ws])

        with pytest.raises(PathValidationError, match="traversal"):
            wm.validate_workspace_path("../secret.py")

        # Simulate symlink component inside workspace pointing outside
        link_path = ws / "escape_link"
        with patch.object(Path, "is_symlink", autospec=True) as mock_sym:
            mock_sym.side_effect = lambda self: self == link_path
            with pytest.raises(PathValidationError, match="Symlink escape"):
                wm.validate_workspace_path(link_path / "main.py")


class TestAtomicCodingAndBackups:
    """Tests for atomic file writes, backup creation, recovery, and overwrite protection."""

    def test_create_edit_backup_and_recovery(self, tmp_path):
        ws = tmp_path / "ws"
        ws.mkdir()
        backups = tmp_path / "backups"
        wm = WorkspaceManager([ws])
        bm = BackupManager(backup_dir=backups)
        editor = CodeEditor(wm, bm)
        reader = CodeReader(wm)

        # Create file
        res_create = editor.create_code_file("calc.py", "def add(a, b):\n    return a - b\n")
        assert res_create.success is True
        target = ws / "calc.py"
        assert target.is_file()

        # Silent overwrite blocked without confirmation
        res_overwrite = editor.create_code_file("calc.py", "new", overwrite=False)
        assert res_overwrite.requires_confirmation is True

        # Edit atomically with pre-edit backup
        res_edit = editor.edit_code_file(
            "calc.py",
            target_text="return a - b",
            replacement_text="return a + b",
            summary="Fix addition bug",
        )
        assert res_edit.success is True
        backup_file = Path(res_edit.data["backup_path"])
        assert backup_file.is_file()
        assert "return a + b" in target.read_text(encoding="utf-8")

        # Restore backup
        bm.restore_backup(backup_file, target)
        assert "return a - b" in target.read_text(encoding="utf-8")

        # Change summary tracked
        summary = editor.get_change_summary()
        assert len(summary.data["changes"]) == 2

        # Read code file and inspect workspace
        read_res = reader.read_code_file("calc.py")
        assert read_res.success is True
        tree_res = reader.inspect_workspace(".")
        assert tree_res.success is True
        assert "calc.py" in tree_res.data["tree"]

        # Delete code file requires confirmation and sends to Recycle Bin with backup
        del_unconf = editor.delete_code_file("calc.py", confirmed=False)
        assert del_unconf.requires_confirmation is True
        with patch("starva.coding.code_editor.send2trash") as mock_trash:
            del_ok = editor.delete_code_file("calc.py", confirmed=True)
            assert del_ok.success is True
            mock_trash.assert_called_once()

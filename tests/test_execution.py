"""Unit tests for Controlled Command Execution (Module D)."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

import pytest

from starva.coding.workspace_manager import WorkspaceManager
from starva.execution.command_registry import CommandRegistry, CommandSpec, CommandValidationError
from starva.execution.command_runner import CommandRunner


class TestCommandSecurity:
    """Tests for argument validation, unauthorized script blocking, and timeouts."""

    def test_rejects_command_argument_injection_and_disallowed_subcommands(self, tmp_path):
        ws = tmp_path / "ws"
        ws.mkdir()
        wm = WorkspaceManager([ws])
        reg = CommandRegistry(wm)

        with pytest.raises(CommandValidationError, match="not permitted"):
            reg.build_git_readonly_command("push --force", workspace=str(ws))

        with pytest.raises(CommandValidationError, match="Unsupported npm action"):
            reg.build_npm_command("install evil-pkg && whoami", workspace=str(ws))

    def test_rejects_unauthorized_script_outside_workspace(self, tmp_path):
        ws = tmp_path / "ws"
        ws.mkdir()
        outside = tmp_path / "evil.py"
        outside.write_text("print('pwn')", encoding="utf-8")

        wm = WorkspaceManager([ws])
        reg = CommandRegistry(wm)
        runner = CommandRunner(wm, reg)

        res = runner.run_python_script(str(outside), workspace=str(ws), confirmed=True)
        assert res.success is False
        assert "outside allowed" in res.message

    def test_requires_confirmation_before_running_project_scripts(self, tmp_path):
        ws = tmp_path / "ws"
        ws.mkdir()
        script = ws / "app.py"
        script.write_text("print('hello')", encoding="utf-8")

        wm = WorkspaceManager([ws])
        reg = CommandRegistry(wm)
        runner = CommandRunner(wm, reg)

        res = runner.run_python_script("app.py", workspace=str(ws), confirmed=False)
        assert res.requires_confirmation is True

        res_ok = runner.run_python_script("app.py", workspace=str(ws), confirmed=True)
        assert res_ok.success is True
        assert "hello" in res_ok.data["stdout"]

    def test_execution_timeout_kills_process_tree(self, tmp_path):
        ws = tmp_path / "ws"
        ws.mkdir()
        wm = WorkspaceManager([ws])
        reg = CommandRegistry(wm)
        runner = CommandRunner(wm, reg, default_timeout=1)

        spec = CommandSpec(
            executable=sys.executable,
            args=["-c", "import time; time.sleep(10)"],
            requires_confirmation=False,
            description="Sleep test",
        )
        res = runner.execute_spec(spec, workspace=str(ws), confirmed=True, timeout=1)
        assert res.success is False
        assert "timed out" in res.message.lower()

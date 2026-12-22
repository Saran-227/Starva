"""Unit tests for Phase 3 Windows Desktop Control, File Management, and Security."""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from starva.agent import StarvaAgent
from starva.brain import OllamaBrain
from starva.config import AppConfig, ConfigError, DesktopConfig, load_config, validate_config
from starva.safety.confirmation_manager import ConfirmationManager
from starva.safety.path_validator import PathValidationError, PathValidator
from starva.safety.permissions import PermissionDeniedError, PermissionLevel, PermissionPolicy
from starva.tools.application_control import ApplicationControl
from starva.tools.desktop import build_desktop_tool_registry
from starva.tools.file_manager import FileManager
from starva.tools.keyboard_control import KeyboardControl
from starva.tools.mouse_control import MouseControl
from starva.tools.process_manager import ProcessManager
from starva.tools.screenshot import ScreenshotTool
from starva.tools.tool_registry import ToolResult


class TestDesktopConfig:
    """Tests for DesktopConfig loading and validation."""

    def test_default_desktop_config_valid(self):
        cfg = AppConfig()
        validate_config(cfg)
        assert cfg.desktop.enabled is True
        assert cfg.desktop.confirmation_timeout == 30
        assert "vscode" in cfg.desktop.application_aliases

    def test_invalid_confirmation_timeout_raises(self):
        cfg = AppConfig()
        cfg.desktop.confirmation_timeout = 0
        with pytest.raises(ConfigError, match="confirmation_timeout"):
            validate_config(cfg)

    def test_invalid_max_type_length_raises(self):
        cfg = AppConfig()
        cfg.desktop.max_type_length = -10
        with pytest.raises(ConfigError, match="max_type_length"):
            validate_config(cfg)


class TestSecurityAndPermissions:
    """Tests for PermissionPolicy, PathValidator, and ConfirmationManager."""

    def test_permission_levels(self):
        policy = PermissionPolicy(require_confirmation_for_moderate=False)
        assert policy.evaluate(PermissionLevel.LOW) == "ALLOW"
        assert policy.evaluate(PermissionLevel.MODERATE) == "ALLOW"
        assert policy.evaluate(PermissionLevel.MODERATE, will_overwrite=True) == "CONFIRM"
        assert policy.evaluate(PermissionLevel.HIGH) == "CONFIRM"
        with pytest.raises(PermissionDeniedError):
            policy.evaluate(PermissionLevel.PROHIBITED)

    def test_prohibited_text_detection(self):
        bad, _ = PermissionPolicy.is_prohibited_text("disable windows defender")
        assert bad is True
        ok, _ = PermissionPolicy.is_prohibited_text("open visual studio code")
        assert ok is False

    def test_path_validator_allows_configured_dir_and_rejects_traversal(self, tmp_path):
        allowed = tmp_path / "workspace"
        allowed.mkdir()
        validator = PathValidator([allowed])

        valid = validator.resolve_and_validate("notes.txt", base_dir=allowed)
        assert valid == (allowed / "notes.txt").resolve()

        with pytest.raises(PathValidationError, match="traversal"):
            validator.resolve_and_validate("../secret.txt", base_dir=allowed)

        with pytest.raises(PathValidationError, match="outside allowed"):
            validator.resolve_and_validate(tmp_path / "outside.txt")

    def test_path_validator_rejects_windows_system_and_credentials(self, tmp_path):
        validator = PathValidator([tmp_path])
        with pytest.raises(PathValidationError):
            validator.resolve_and_validate(r"C:\Windows\System32\drivers\etc\hosts")
        with pytest.raises(PathValidationError):
            validator.resolve_and_validate(r"C:\Users\Test\.ssh\id_rsa")

    def test_confirmation_manager_lifecycle(self):
        mgr = ConfirmationManager(timeout_seconds=30)
        mgr.request_confirmation(
            tool_name="delete_item",
            arguments={"path": "report.txt"},
            description="Delete report.txt?",
            target_keywords=["report.txt", "delete"],
            executor=lambda: ToolResult(success=True, message="Deleted report.txt"),
        )
        # Random bare "yes" must NOT confirm
        status, _ = mgr.evaluate_response("yes")
        assert status == "AMBIGUOUS"

        # Specific confirmation matches
        status, action = mgr.evaluate_response("Yes, delete report.txt.")
        assert status == "CONFIRMED"
        assert action is not None
        assert action.executor().success is True

    def test_confirmation_manager_expiration(self):
        mgr = ConfirmationManager(timeout_seconds=1)
        action = mgr.request_confirmation(
            tool_name="delete_item",
            arguments={},
            description="Delete file?",
            target_keywords=["file"],
            executor=lambda: ToolResult(success=True, message="ok"),
        )
        action.expires_at = time.monotonic() - 1.0
        status, _ = mgr.evaluate_response("yes delete file")
        assert status == "EXPIRED"


class TestApplicationControl:
    """Tests for ApplicationControl and ProcessManager."""

    def test_alias_resolution(self):
        ctrl = ApplicationControl(aliases={"vscode": ["code", "visual studio code", "vs code"]})
        assert ctrl.resolve_alias("Visual Studio Code") == "vscode"
        assert ctrl.resolve_alias("vs code") == "vscode"
        assert ctrl.resolve_alias("unknown_app_xyz") is None

    def test_open_unknown_application(self):
        ctrl = ApplicationControl(aliases={"notepad": ["notepad"]})
        res = ctrl.open_application("nonexistent_app")
        assert res.success is False
        assert "Unknown application" in res.message

    def test_open_not_installed_application(self):
        ctrl = ApplicationControl(
            aliases={"pycharm": ["pycharm"]},
            custom_paths={"pycharm": r"C:\does_not_exist\pycharm64.exe"},
        )
        res = ctrl.open_application("pycharm")
        assert res.success is False
        assert "not appear to be installed" in res.message

    @patch("starva.tools.application_control.subprocess.Popen")
    def test_open_known_application_mocked(self, mock_popen, tmp_path):
        fake_exe = tmp_path / "Code.exe"
        fake_exe.write_text("exe", encoding="utf-8")
        ctrl = ApplicationControl(
            aliases={"vscode": ["visual studio code"]},
            custom_paths={"vscode": str(fake_exe)},
        )
        res = ctrl.open_application("Visual Studio Code")
        assert res.success is True
        mock_popen.assert_called_once()

    def test_safe_process_closing_rejects_unvalidated_and_confirms_unsaved(self):
        pm = ProcessManager()
        # Unvalidated process name
        res_unknown = pm.close_application("arbitrary_malware_or_system")
        assert res_unknown.success is False

        # Validated app requiring confirmation
        with patch.object(pm, "find_running_pids", return_value=[1234]):
            res_confirm = pm.close_application("notepad", confirmed=False)
            assert res_confirm.requires_confirmation is True

        # Confirmed close terminates mocked process
        mock_proc = MagicMock()
        with patch.object(pm, "find_running_pids", return_value=[1234]), \
             patch("starva.tools.process_manager.psutil.Process", return_value=mock_proc):
            res_closed = pm.close_application("notepad", confirmed=True)
            assert res_closed.success is True
            mock_proc.terminate.assert_called_once()


class TestFileManager:
    """Tests for FileManager within allowed paths."""

    def test_folder_and_file_lifecycle(self, tmp_path):
        validator = PathValidator([tmp_path])
        fm = FileManager(path_validator=validator)

        # Create folder
        res_dir = fm.create_folder("AI Projects", destination=str(tmp_path))
        assert res_dir.success is True
        project_dir = tmp_path / "AI Projects"
        assert project_dir.is_dir()

        # Create file
        res_file = fm.create_file("hello.py", content="print('hi')", destination=str(project_dir))
        assert res_file.success is True

        # Read file
        res_read = fm.read_file(str(project_dir / "hello.py"))
        assert res_read.success is True
        assert "print('hi')" in res_read.data["content"]

        # Rename file
        res_ren = fm.rename_item(str(project_dir / "hello.py"), "main.py")
        assert res_ren.success is True
        assert (project_dir / "main.py").is_file()

        # List directory
        res_list = fm.list_directory(str(project_dir))
        assert res_list.success is True
        assert "main.py" in res_list.data["files"]

        # Move file
        sub = tmp_path / "archive"
        sub.mkdir()
        res_move = fm.move_item(str(project_dir / "main.py"), str(sub))
        assert res_move.success is True
        assert (sub / "main.py").is_file()

    def test_delete_requires_confirmation_and_uses_send2trash(self, tmp_path):
        validator = PathValidator([tmp_path])
        fm = FileManager(path_validator=validator)
        target = tmp_path / "report.txt"
        target.write_text("data", encoding="utf-8")

        res_unconfirmed = fm.delete_item(str(target), confirmed=False)
        assert res_unconfirmed.requires_confirmation is True
        assert target.exists()

        with patch("starva.tools.file_manager.send2trash") as mock_trash:
            res_confirmed = fm.delete_item(str(target), confirmed=True)
            assert res_confirmed.success is True
            mock_trash.assert_called_once_with(str(target.resolve()))

    def test_unauthorized_path_rejected(self, tmp_path):
        allowed = tmp_path / "allowed"
        allowed.mkdir()
        fm = FileManager(path_validator=PathValidator([allowed]))

        res = fm.create_folder("bad", destination=str(tmp_path))
        assert res.success is False
        assert "outside allowed" in res.message


class TestKeyboardMouseScreenshot:
    """Tests for KeyboardControl, MouseControl, and ScreenshotTool using mocks."""

    def test_keyboard_actions_and_limits(self):
        mock_pag = MagicMock()
        kbd = KeyboardControl(max_type_length=10)

        with patch.object(KeyboardControl, "_get_pyautogui", return_value=mock_pag):
            res_ok = kbd.type_text("Hello", press_enter=True)
            assert res_ok.success is True
            mock_pag.write.assert_called_once_with("Hello", interval=0.01)
            mock_pag.press.assert_called_once_with("enter")

            res_too_long = kbd.type_text("A" * 50)
            assert res_too_long.success is False

            res_blocked = kbd.hotkey(["win", "r"])
            assert res_blocked.success is False
            assert "blocked" in res_blocked.message

            res_hotkey = kbd.hotkey(["ctrl", "c"])
            assert res_hotkey.success is True
            mock_pag.hotkey.assert_called_once_with("ctrl", "c")

    def test_mouse_actions_and_coordinate_bounds(self):
        mock_pag = MagicMock()
        mock_pag.size.return_value = (1920, 1080)
        mouse = MouseControl(max_scroll_amount=10)

        with patch.object(MouseControl, "_get_pyautogui", return_value=mock_pag):
            res_oob = mouse.click(x=5000, y=500)
            assert res_oob.success is False
            assert "outside screen bounds" in res_oob.message

            res_ok = mouse.click(x=100, y=200, button="left", clicks=2)
            assert res_ok.success is True
            mock_pag.click.assert_called_once_with(x=100, y=200, clicks=2, button="left")

            res_scroll = mouse.scroll(50)  # Clamped to 10
            assert res_scroll.success is True
            mock_pag.scroll.assert_called_once_with(10)

    def test_screenshot_mocked_and_invalid_destination(self, tmp_path):
        allowed = tmp_path / "shots"
        allowed.mkdir()
        validator = PathValidator([allowed])
        tool = ScreenshotTool(screenshot_dir=str(allowed), path_validator=validator)

        mock_pag = MagicMock()
        mock_img = MagicMock()
        mock_pag.screenshot.return_value = mock_img

        with patch.object(ScreenshotTool, "_get_pyautogui", return_value=mock_pag):
            res = tool.take_screenshot()
            assert res.success is True
            mock_img.save.assert_called_once()

        res_bad = tool.take_screenshot(destination=str(tmp_path / "forbidden"))
        assert res_bad.success is False
        assert "outside allowed" in res_bad.message


class TestAgentToolIntegration:
    """Integration tests for StarvaAgent structured tool calling & confirmation."""

    def test_agent_executes_tool_and_reports_result(self, tmp_path):
        cfg = DesktopConfig(allowed_directories=[str(tmp_path)])
        registry = build_desktop_tool_registry(cfg)

        mock_brain = MagicMock(spec=OllamaBrain)
        mock_brain.chat_with_tools.side_effect = [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "function": {
                            "name": "create_folder",
                            "arguments": {"folder_name": "AI Projects", "destination": str(tmp_path)},
                        }
                    }
                ],
            },
            {
                "role": "assistant",
                "content": "I have created the AI Projects folder.",
            },
        ]

        agent = StarvaAgent(brain=mock_brain, desktop_config=cfg, tool_registry=registry)
        reply = agent.ask("Create a folder called AI Projects")
        assert "AI Projects" in reply
        assert (tmp_path / "AI Projects").is_dir()

    def test_agent_confirmation_workflow_for_deletion(self, tmp_path):
        cfg = DesktopConfig(allowed_directories=[str(tmp_path)])
        registry = build_desktop_tool_registry(cfg)
        target = tmp_path / "report.txt"
        target.write_text("important", encoding="utf-8")

        mock_brain = MagicMock(spec=OllamaBrain)
        mock_brain.chat_with_tools.return_value = {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": "delete_item",
                        "arguments": {"path": str(target)},
                    }
                }
            ],
        }

        agent = StarvaAgent(brain=mock_brain, desktop_config=cfg, tool_registry=registry)

        # First request triggers confirmation prompt
        prompt_reply = agent.ask("Delete report.txt")
        assert "delete report.txt" in prompt_reply.lower()
        assert target.exists()

        # Bare "yes" is rejected as ambiguous
        ambiguous_reply = agent.ask("yes")
        assert "confirm unambiguously" in ambiguous_reply.lower()
        assert target.exists()

        # Explicit confirmation executes via send2trash
        with patch("starva.tools.file_manager.send2trash") as mock_trash:
            final_reply = agent.ask("Yes, delete report.txt")
            assert "Recycle Bin" in final_reply
            mock_trash.assert_called_once()

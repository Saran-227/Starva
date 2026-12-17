"""Unit tests for configuration, state manager, and CLI controller."""

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from starva.cli import build_parser, get_status, main, start_starva, stop_starva
from starva.config import AppConfig, ConfigError, load_config, validate_config
from starva.state import AgentStatus, StateManager


class TestConfig:
    """Tests for configuration parsing and validation."""

    def test_default_config(self):
        config = AppConfig()
        validate_config(config)
        assert config.ollama.base_url == "http://localhost:11434"
        assert config.ollama.model == "qwen2.5:3b"
        assert config.logging.level == "INFO"

    def test_load_config_from_missing_file_falls_back(self, tmp_path):
        missing_file = tmp_path / "does_not_exist.json"
        config = load_config(missing_file)
        assert config.ollama.model == "qwen2.5:3b"

    def test_load_config_valid_json(self, tmp_path):
        cfg_file = tmp_path / "settings.json"
        cfg_data = {
            "ollama": {
                "base_url": "http://10.0.0.1:11434",
                "model": "deepseek-r1:1.5b",
                "request_timeout": 45,
                "connect_timeout": 10,
            },
            "agent": {
                "name": "STARVA_TEST",
                "max_history_turns": 15,
            },
            "logging": {
                "level": "DEBUG",
            },
        }
        cfg_file.write_text(json.dumps(cfg_data), encoding="utf-8")

        config = load_config(cfg_file)
        assert config.ollama.base_url == "http://10.0.0.1:11434"
        assert config.ollama.model == "deepseek-r1:1.5b"
        assert config.ollama.request_timeout == 45
        assert config.ollama.connect_timeout == 10
        assert config.agent.name == "STARVA_TEST"
        assert config.agent.max_history_turns == 15
        assert config.logging.level == "DEBUG"

    def test_load_config_malformed_json_raises(self, tmp_path):
        bad_file = tmp_path / "corrupt.json"
        bad_file.write_text("{not valid json", encoding="utf-8")
        with pytest.raises(ConfigError):
            load_config(bad_file)

    def test_validate_config_invalid_url(self):
        config = AppConfig()
        config.ollama.base_url = "ftp://invalid-url"
        with pytest.raises(ConfigError, match="Invalid Ollama base_url"):
            validate_config(config)

    def test_validate_config_empty_model(self):
        config = AppConfig()
        config.ollama.model = "   "
        with pytest.raises(ConfigError, match="Ollama model cannot be empty"):
            validate_config(config)

    def test_validate_config_negative_timeout(self):
        config = AppConfig()
        config.ollama.request_timeout = -5
        with pytest.raises(ConfigError, match="positive integer"):
            validate_config(config)

    def test_validate_config_invalid_logging_level(self):
        config = AppConfig()
        config.logging.level = "SUPER_HIGH"
        with pytest.raises(ConfigError, match="Invalid logging level"):
            validate_config(config)


class TestStateManager:
    """Tests for StateManager and PID file operations."""

    def test_pid_lifecycle(self, tmp_path):
        pid_file = tmp_path / "test.pid"
        state_file = tmp_path / "state.json"
        mgr = StateManager(state_file=state_file, pid_file=pid_file)

        assert mgr.read_pid() is None
        mgr.write_pid(12345)
        assert mgr.read_pid() == 12345

        mgr.remove_pid()
        assert mgr.read_pid() is None

    def test_state_saving_and_loading(self, tmp_path):
        pid_file = tmp_path / "test.pid"
        state_file = tmp_path / "state.json"
        mgr = StateManager(state_file=state_file, pid_file=pid_file)

        saved = mgr.save_state(
            status=AgentStatus.RUNNING,
            pid=999,
            model="qwen2.5:3b",
            details={"test": "data"},
        )
        assert saved["status"] == "RUNNING"
        assert saved["pid"] == 999

        loaded = mgr.load_state()
        assert loaded["status"] == "RUNNING"
        assert loaded["pid"] == 999
        assert loaded["model"] == "qwen2.5:3b"

    def test_is_process_running_current_pid(self, tmp_path):
        mgr = StateManager(state_file=tmp_path / "s.json", pid_file=tmp_path / "p.pid")
        current_pid = os.getpid()
        assert mgr.is_process_running(current_pid) is True

    def test_is_process_running_dead_pid(self, tmp_path):
        mgr = StateManager(state_file=tmp_path / "s.json", pid_file=tmp_path / "p.pid")
        assert mgr.is_process_running(999999999) is False

    def test_cleanup_resets_state_and_removes_pid(self, tmp_path):
        pid_file = tmp_path / "test.pid"
        state_file = tmp_path / "state.json"
        mgr = StateManager(state_file=state_file, pid_file=pid_file)
        mgr.write_pid(123)
        mgr.save_state(status=AgentStatus.RUNNING, pid=123)

        mgr.cleanup()
        assert mgr.read_pid() is None
        state = mgr.load_state()
        assert state["status"] == "STOPPED"
        assert state["pid"] is None


class TestCLI:
    """Tests for CLI arguments and launcher operations."""

    def test_cli_parser_commands(self):
        parser = build_parser()
        args_start = parser.parse_args(["start"])
        assert args_start.command == "start"

        args_stop = parser.parse_args(["stop"])
        assert args_stop.command == "stop"

        args_status = parser.parse_args(["status"])
        assert args_status.command == "status"

        args_start_flags = parser.parse_args(["start", "--detached", "--model", "mistral:7b"])
        assert args_start_flags.detached is True
        assert args_start_flags.model == "mistral:7b"

    def test_stop_when_not_running(self, tmp_path):
        config = AppConfig()
        config.process.pid_file = str(tmp_path / "test.pid")
        config.process.state_file = str(tmp_path / "state.json")

        code = stop_starva(config)
        assert code == 0

    def test_status_when_stopped(self, tmp_path):
        config = AppConfig()
        config.process.pid_file = str(tmp_path / "test.pid")
        config.process.state_file = str(tmp_path / "state.json")

        with patch("starva.brain.OllamaBrain.is_running", return_value=False):
            code = get_status(config)
            assert code == 0

    def test_start_already_running(self, tmp_path):
        config = AppConfig()
        config.process.pid_file = str(tmp_path / "test.pid")
        config.process.state_file = str(tmp_path / "state.json")

        state_mgr = StateManager(config.process.state_file, config.process.pid_file)
        # Use our own pid so is_process_running returns True
        state_mgr.write_pid(os.getpid())

        code = start_starva(config)
        assert code == 1

    @patch("subprocess.Popen")
    @patch("starva.brain.OllamaBrain.is_running", return_value=True)
    @patch("starva.brain.OllamaBrain.model_exists", return_value=True)
    def test_start_success(self, mock_model_exists, mock_is_running, mock_popen, tmp_path):
        config = AppConfig()
        config.process.pid_file = str(tmp_path / "test.pid")
        config.process.state_file = str(tmp_path / "state.json")

        mock_proc = MagicMock()
        mock_proc.pid = 98765
        mock_proc.poll.return_value = None  # Process is running
        mock_popen.return_value = mock_proc

        code = start_starva(config, detached=True)
        assert code == 0

        state_mgr = StateManager(config.process.state_file, config.process.pid_file)
        assert state_mgr.read_pid() == 98765

    @patch("starva.brain.OllamaBrain.is_running", return_value=False)
    def test_start_ollama_offline_fails(self, mock_is_running, tmp_path):
        config = AppConfig()
        config.process.pid_file = str(tmp_path / "test.pid")
        config.process.state_file = str(tmp_path / "state.json")

        code = start_starva(config)
        assert code == 1

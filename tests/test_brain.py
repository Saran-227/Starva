"""Unit tests for OllamaBrain and StarvaAgent."""

import json
from unittest.mock import MagicMock, patch
import pytest
import requests

from starva.agent import StarvaAgent
from starva.brain import (
    BrainError,
    OllamaBrain,
    OllamaConnectionError,
    OllamaModelNotFoundError,
    OllamaResponseError,
    OllamaTimeoutError,
)
from starva.security import SecurityPolicy


class TestOllamaBrain:
    """Tests for OllamaBrain class."""

    def test_init_defaults(self):
        brain = OllamaBrain()
        assert brain.base_url == "http://localhost:11434"
        assert brain.model == "qwen2.5:3b"
        assert brain.request_timeout == 60
        assert brain.connect_timeout == 5

    def test_init_custom(self):
        brain = OllamaBrain(
            base_url="http://127.0.0.1:11434/",
            model="mistral:latest",
            request_timeout=30,
            connect_timeout=3,
        )
        assert brain.base_url == "http://127.0.0.1:11434"
        assert brain.model == "mistral:latest"
        assert brain.timeout_tuple == (3, 30)

    @patch("requests.Session.get")
    def test_is_running_true(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_get.return_value = mock_resp

        brain = OllamaBrain()
        assert brain.is_running() is True
        mock_get.assert_called_once()

    @patch("requests.Session.get")
    def test_is_running_connection_error(self, mock_get):
        mock_get.side_effect = requests.exceptions.ConnectionError("Offline")

        brain = OllamaBrain()
        assert brain.is_running() is False

    @patch("requests.Session.get")
    def test_is_running_timeout(self, mock_get):
        mock_get.side_effect = requests.exceptions.Timeout("Timeout")

        brain = OllamaBrain()
        assert brain.is_running() is False

    @patch("requests.Session.get")
    def test_list_models_success(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "models": [
                {"name": "qwen2.5:3b", "size": 1900000000},
                {"name": "llama3.2:1b", "size": 1200000000},
            ]
        }
        mock_get.return_value = mock_resp

        brain = OllamaBrain()
        models = brain.list_models()
        assert models == ["qwen2.5:3b", "llama3.2:1b"]

    @patch("requests.Session.get")
    def test_list_models_connection_error(self, mock_get):
        mock_get.side_effect = requests.exceptions.ConnectionError("Refused")
        brain = OllamaBrain()
        with pytest.raises(OllamaConnectionError):
            brain.list_models()

    @patch("requests.Session.get")
    def test_list_models_timeout(self, mock_get):
        mock_get.side_effect = requests.exceptions.Timeout("Timed out")
        brain = OllamaBrain()
        with pytest.raises(OllamaTimeoutError):
            brain.list_models()

    @patch("requests.Session.get")
    def test_list_models_malformed_json(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.side_effect = ValueError("Invalid JSON")
        mock_get.return_value = mock_resp
        brain = OllamaBrain()
        with pytest.raises(OllamaResponseError):
            brain.list_models()

    @patch("requests.Session.get")
    def test_model_exists_true_and_false(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {"models": [{"name": "qwen2.5:3b"}]}
        mock_get.return_value = mock_resp

        brain = OllamaBrain(model="qwen2.5:3b")
        assert brain.model_exists("qwen2.5:3b") is True
        assert brain.model_exists("qwen2.5:3b:latest") is True
        assert brain.model_exists("mistral:7b") is False

    @patch("requests.Session.get")
    def test_verify_readiness_all_ok(self, mock_get):
        # First call is /api/version, second call is /api/tags
        ver_resp = MagicMock(status_code=200)
        tags_resp = MagicMock(status_code=200)
        tags_resp.json.return_value = {"models": [{"name": "qwen2.5:3b"}]}
        mock_get.side_effect = [ver_resp, tags_resp]

        brain = OllamaBrain(model="qwen2.5:3b")
        ready, msg = brain.verify_readiness()
        assert ready is True
        assert "qwen2.5:3b" in msg

    @patch("requests.Session.get")
    def test_verify_readiness_server_down(self, mock_get):
        mock_get.side_effect = requests.exceptions.ConnectionError("Offline")
        brain = OllamaBrain()
        ready, msg = brain.verify_readiness()
        assert ready is False
        assert "not running" in msg

    @patch("requests.Session.get")
    def test_verify_readiness_model_missing(self, mock_get):
        ver_resp = MagicMock(status_code=200)
        tags_resp = MagicMock(status_code=200)
        tags_resp.json.return_value = {"models": [{"name": "other-model:latest"}]}
        mock_get.side_effect = [ver_resp, tags_resp]

        brain = OllamaBrain(model="qwen2.5:3b")
        ready, msg = brain.verify_readiness()
        assert ready is False
        assert "is not installed" in msg

    @patch("requests.Session.post")
    def test_chat_non_stream_success(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "model": "qwen2.5:3b",
            "message": {"role": "assistant", "content": "I am STARVA."},
            "done": True,
        }
        mock_post.return_value = mock_resp

        brain = OllamaBrain()
        response = brain.chat([{"role": "user", "content": "Who are you?"}], stream=False)
        assert response == "I am STARVA."

    @patch("requests.Session.post")
    def test_chat_connection_error(self, mock_post):
        mock_post.side_effect = requests.exceptions.ConnectionError("Disconnected")
        brain = OllamaBrain()
        with pytest.raises(OllamaConnectionError):
            brain.chat([{"role": "user", "content": "Hello"}])

    @patch("requests.Session.post")
    def test_chat_model_404(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        http_err = requests.exceptions.HTTPError("404 Not Found", response=mock_resp)
        mock_resp.raise_for_status.side_effect = http_err
        mock_post.return_value = mock_resp

        brain = OllamaBrain(model="nonexistent")
        with pytest.raises(OllamaModelNotFoundError):
            brain.chat([{"role": "user", "content": "Hello"}])

    @patch("requests.Session.post")
    def test_chat_streaming(self, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        lines = [
            json.dumps({"message": {"content": "Hello"}, "done": False}),
            json.dumps({"message": {"content": " world!"}, "done": True}),
        ]
        mock_resp.iter_lines.return_value = lines
        mock_post.return_value = mock_resp

        brain = OllamaBrain()
        tokens = list(brain.chat([{"role": "user", "content": "Hi"}], stream=True))
        assert tokens == ["Hello", " world!"]


class TestStarvaAgent:
    """Tests for StarvaAgent conversation and safety."""

    def test_agent_initialization(self):
        brain = OllamaBrain()
        agent = StarvaAgent(brain=brain, system_prompt="Test system prompt")
        history = agent.get_history(include_system=True)
        assert len(history) == 1
        assert history[0]["role"] == "system"
        assert history[0]["content"] == "Test system prompt"
        assert agent.turn_count == 0

    @patch.object(OllamaBrain, "chat")
    def test_agent_ask_records_history(self, mock_chat):
        mock_chat.return_value = "Hello, user!"
        brain = OllamaBrain()
        agent = StarvaAgent(brain=brain)

        reply = agent.ask("Hello STARVA")
        assert reply == "Hello, user!"
        assert agent.turn_count == 1

        history = agent.get_history()
        assert len(history) == 2
        assert history[0] == {"role": "user", "content": "Hello STARVA"}
        assert history[1] == {"role": "assistant", "content": "Hello, user!"}

    def test_agent_safety_guardrail(self):
        brain = OllamaBrain()
        agent = StarvaAgent(brain=brain)
        dangerous_input = "rmdir /s /q C:\\"
        response = agent.ask(dangerous_input)
        assert "Security Notice" in response
        assert agent.turn_count == 0  # Not added to conversation

    def test_agent_empty_input(self):
        brain = OllamaBrain()
        agent = StarvaAgent(brain=brain)
        response = agent.ask("   ")
        assert "non-empty" in response

    def test_agent_reset_history(self):
        brain = OllamaBrain()
        agent = StarvaAgent(brain=brain)
        agent._history.append({"role": "user", "content": "test"})
        agent.reset_history()
        assert len(agent.get_history()) == 0
        assert agent.get_history(include_system=True)[0]["role"] == "system"

    def test_agent_tool_registry(self):
        brain = OllamaBrain()
        agent = StarvaAgent(brain=brain)
        agent.register_tool("calculator", "Calculates expressions", lambda x: eval(x))
        tools = agent.list_tools()
        assert len(tools) == 1
        assert tools[0]["name"] == "calculator"


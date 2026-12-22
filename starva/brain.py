"""Ollama local AI brain interface for STARVA."""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Generator, List, Optional, Tuple, Union
import requests
from requests.exceptions import ConnectionError, HTTPError, RequestException, Timeout

logger = logging.getLogger(__name__)


class BrainError(Exception):
    """Base exception for brain operations."""
    pass


class OllamaConnectionError(BrainError):
    """Raised when connection to Ollama fails."""
    pass


class OllamaModelNotFoundError(BrainError):
    """Raised when the requested model is not found in Ollama."""
    pass


class OllamaTimeoutError(BrainError):
    """Raised when an Ollama request times out."""
    pass


class OllamaResponseError(BrainError):
    """Raised when Ollama returns an error or malformed response."""
    pass


class OllamaBrain:
    """Manages direct HTTP communication with a local Ollama instance."""

    def __init__(
        self,
        base_url: str = "http://localhost:11434",
        model: str = "qwen2.5:3b",
        request_timeout: int = 60,
        connect_timeout: int = 5,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model.strip()
        self.request_timeout = request_timeout
        self.connect_timeout = connect_timeout
        self._session = requests.Session()

    @property
    def timeout_tuple(self) -> Tuple[int, int]:
        """Return (connect_timeout, read_timeout) tuple for requests."""
        return (self.connect_timeout, self.request_timeout)

    def is_running(self) -> bool:
        """Check whether the Ollama server is running and reachable."""
        endpoint = f"{self.base_url}/api/version"
        try:
            resp = self._session.get(endpoint, timeout=(self.connect_timeout, self.connect_timeout))
            return resp.status_code == 200
        except (ConnectionError, Timeout, RequestException):
            return False

    def list_models(self) -> List[str]:
        """Fetch list of all installed models from Ollama."""
        endpoint = f"{self.base_url}/api/tags"
        try:
            resp = self._session.get(endpoint, timeout=self.timeout_tuple)
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name", "") for m in data.get("models", []) if m.get("name")]
            return models
        except ConnectionError as e:
            logger.error("Failed to connect to Ollama at %s: %s", self.base_url, e)
            raise OllamaConnectionError(f"Cannot connect to Ollama at {self.base_url}. Ensure Ollama is running.") from e
        except Timeout as e:
            logger.error("Ollama list_models timed out: %s", e)
            raise OllamaTimeoutError(f"Connection to Ollama timed out at {self.base_url}.") from e
        except (HTTPError, ValueError) as e:
            logger.error("Error retrieving models from Ollama: %s", e)
            raise OllamaResponseError(f"Unexpected response from Ollama: {e}") from e

    def _is_model_in_list(self, target: str, models: List[str]) -> bool:
        """Check if target matches any model in the list (exact or :latest)."""
        target = target.lower()
        target_base = target.split(":")[0] if ":" in target else target
        for m in models:
            m_lower = m.lower()
            if m_lower == target:
                return True
            m_base = m_lower.split(":")[0] if ":" in m_lower else m_lower
            if m_lower == f"{target}:latest" or target == f"{m_lower}:latest":
                return True
            if m_base == target_base and ":" not in target and m_lower.endswith(":latest"):
                return True
        return False

    def model_exists(self, model_name: Optional[str] = None) -> bool:
        """Check whether the specified or configured model exists locally."""
        try:
            models = self.list_models()
        except BrainError:
            return False
        return self._is_model_in_list(model_name or self.model, models)

    def verify_readiness(self) -> Tuple[bool, str]:
        """Verify that Ollama is running and the configured model is installed."""
        if not self.is_running():
            return False, f"Ollama is not running at {self.base_url}. Start Ollama and try again."

        try:
            models = self.list_models()
            if not self._is_model_in_list(self.model, models):
                models_str = ", ".join(models) if models else "None"
                return (
                    False,
                    f"Model '{self.model}' is not installed in Ollama. Available models: [{models_str}]. "
                    f"Run 'ollama pull {self.model}' to download it.",
                )
        except BrainError as e:
            return False, str(e)

        return True, f"Ollama is ready. Model: {self.model}"

    def chat(
        self,
        messages: List[Dict[str, str]],
        stream: bool = False,
    ) -> Union[str, Generator[str, None, None]]:
        """Send a list of messages to Ollama chat API.
        
        Args:
            messages: List of message dicts with 'role' and 'content'.
            stream: If True, yields streaming string tokens.
            
        Returns:
            str if stream=False, Generator[str, None, None] if stream=True.
        """
        endpoint = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": stream,
        }

        try:
            resp = self._session.post(
                endpoint,
                json=payload,
                timeout=self.timeout_tuple,
                stream=stream,
            )
            resp.raise_for_status()
        except ConnectionError as e:
            logger.error("Connection failed while sending chat to Ollama: %s", e)
            raise OllamaConnectionError(f"Connection lost to Ollama at {self.base_url}.") from e
        except Timeout as e:
            logger.error("Chat request to Ollama timed out: %s", e)
            raise OllamaTimeoutError("Chat request to Ollama timed out.") from e
        except HTTPError as e:
            status = resp.status_code if "resp" in locals() else "unknown"
            if status == 404:
                raise OllamaModelNotFoundError(f"Model '{self.model}' not found on Ollama server.") from e
            raise OllamaResponseError(f"Ollama returned HTTP error {status}: {e}") from e

        if stream:
            return self._stream_chat_response(resp)
        else:
            try:
                data = resp.json()
                message = data.get("message", {})
                return message.get("content", "")
            except (ValueError, KeyError) as e:
                raise OllamaResponseError(f"Malformed JSON response from Ollama: {e}") from e

    def chat_with_tools(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Send messages with optional structured tool definitions to Ollama /api/chat.

        Returns the raw assistant message dict, which may contain 'content' and/or 'tool_calls'.
        """
        endpoint = f"{self.base_url}/api/chat"
        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools

        try:
            resp = self._session.post(
                endpoint,
                json=payload,
                timeout=self.timeout_tuple,
                stream=False,
            )
            resp.raise_for_status()
        except ConnectionError as e:
            logger.error("Connection failed while sending tool chat to Ollama: %s", e)
            raise OllamaConnectionError(f"Connection lost to Ollama at {self.base_url}.") from e
        except Timeout as e:
            logger.error("Tool chat request to Ollama timed out: %s", e)
            raise OllamaTimeoutError("Chat request to Ollama timed out.") from e
        except HTTPError as e:
            status = resp.status_code if "resp" in locals() else "unknown"
            if status == 404:
                raise OllamaModelNotFoundError(f"Model '{self.model}' not found on Ollama server.") from e
            raise OllamaResponseError(f"Ollama returned HTTP error {status}: {e}") from e

        try:
            data = resp.json()
            return dict(data.get("message", {}))
        except (ValueError, TypeError) as e:
            raise OllamaResponseError(f"Malformed JSON response from Ollama: {e}") from e

    def _stream_chat_response(self, response: requests.Response) -> Generator[str, None, None]:
        """Yield tokens from a streaming chat response."""
        try:
            for line in response.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                    message = chunk.get("message", {})
                    token = message.get("content", "")
                    if token:
                        yield token
                    if chunk.get("done", False):
                        break
                except json.JSONDecodeError:
                    continue
        except (ConnectionError, Timeout) as e:
            logger.warning("Stream interrupted: %s", e)
            raise OllamaResponseError(f"Stream interrupted by connection error: {e}") from e

    def generate(
        self,
        prompt: str,
        stream: bool = False,
        system: Optional[str] = None,
    ) -> Union[str, Generator[str, None, None]]:
        """Generate response from a raw prompt."""
        endpoint = f"{self.base_url}/api/generate"
        payload: Dict[str, Any] = {
            "model": self.model,
            "prompt": prompt,
            "stream": stream,
        }
        if system:
            payload["system"] = system

        try:
            resp = self._session.post(
                endpoint,
                json=payload,
                timeout=self.timeout_tuple,
                stream=stream,
            )
            resp.raise_for_status()
        except ConnectionError as e:
            raise OllamaConnectionError(f"Connection lost to Ollama at {self.base_url}.") from e
        except Timeout as e:
            raise OllamaTimeoutError("Generate request to Ollama timed out.") from e
        except HTTPError as e:
            status = resp.status_code if "resp" in locals() else "unknown"
            if status == 404:
                raise OllamaModelNotFoundError(f"Model '{self.model}' not found on Ollama server.") from e
            raise OllamaResponseError(f"Ollama returned HTTP error {status}: {e}") from e

        if stream:
            return self._stream_generate_response(resp)
        else:
            try:
                data = resp.json()
                return data.get("response", "")
            except (ValueError, KeyError) as e:
                raise OllamaResponseError(f"Malformed JSON response from Ollama: {e}") from e

    def _stream_generate_response(self, response: requests.Response) -> Generator[str, None, None]:
        """Yield tokens from a streaming generate response."""
        try:
            for line in response.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                    token = chunk.get("response", "")
                    if token:
                        yield token
                    if chunk.get("done", False):
                        break
                except json.JSONDecodeError:
                    continue
        except (ConnectionError, Timeout) as e:
            raise OllamaResponseError(f"Stream interrupted: {e}") from e

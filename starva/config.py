"""Configuration manager for STARVA."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

# Base directory of the project
BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = BASE_DIR / "config" / "settings.json"


class ConfigError(Exception):
    """Raised when configuration validation or loading fails."""
    pass


@dataclass
class OllamaConfig:
    """Ollama API connection settings."""
    base_url: str = "http://localhost:11434"
    model: str = "qwen2.5:3b"
    request_timeout: int = 60
    connect_timeout: int = 5


@dataclass
class AgentConfig:
    """Agent runtime behavior and prompt settings."""
    name: str = "STARVA"
    system_prompt: str = (
        "You are STARVA, an intelligent, helpful, and concise local AI desktop "
        "assistant running completely offline on Windows. Answer questions clearly "
        "and assist the user with their tasks."
    )
    max_history_turns: int = 20


@dataclass
class LoggingConfig:
    """Logging settings."""
    level: str = "INFO"
    log_file: str = "logs/starva.log"
    max_bytes: int = 10485760  # 10 MB
    backup_count: int = 5


@dataclass
class ProcessConfig:
    """Process management settings."""
    pid_file: str = "data/starva.pid"
    state_file: str = "data/state.json"


@dataclass
class AppConfig:
    """Root configuration holding all sub-configurations."""
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    process: ProcessConfig = field(default_factory=ProcessConfig)

    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary."""
        return {
            "ollama": {
                "base_url": self.ollama.base_url,
                "model": self.ollama.model,
                "request_timeout": self.ollama.request_timeout,
                "connect_timeout": self.ollama.connect_timeout,
            },
            "agent": {
                "name": self.agent.name,
                "system_prompt": self.agent.system_prompt,
                "max_history_turns": self.agent.max_history_turns,
            },
            "logging": {
                "level": self.logging.level,
                "log_file": self.logging.log_file,
                "max_bytes": self.logging.max_bytes,
                "backup_count": self.logging.backup_count,
            },
            "process": {
                "pid_file": self.process.pid_file,
                "state_file": self.process.state_file,
            },
        }


def validate_config(config: AppConfig) -> None:
    """Validate configuration parameters.
    
    Raises:
        ConfigError: If any parameter is invalid.
    """
    # Ollama validation
    if not config.ollama.base_url:
        raise ConfigError("Ollama base_url cannot be empty.")
    
    parsed_url = urlparse(config.ollama.base_url)
    if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
        raise ConfigError(f"Invalid Ollama base_url format: '{config.ollama.base_url}'. Must start with http:// or https://")

    if not config.ollama.model or not config.ollama.model.strip():
        raise ConfigError("Ollama model cannot be empty.")

    if config.ollama.request_timeout <= 0:
        raise ConfigError("Ollama request_timeout must be a positive integer.")

    if config.ollama.connect_timeout <= 0:
        raise ConfigError("Ollama connect_timeout must be a positive integer.")

    # Agent validation
    if not config.agent.name or not config.agent.name.strip():
        raise ConfigError("Agent name cannot be empty.")

    if config.agent.max_history_turns <= 0:
        raise ConfigError("Agent max_history_turns must be a positive integer.")

    # Logging validation
    valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    if config.logging.level.upper() not in valid_levels:
        raise ConfigError(f"Invalid logging level '{config.logging.level}'. Must be one of {valid_levels}")

    if config.logging.max_bytes <= 0:
        raise ConfigError("Logging max_bytes must be a positive integer.")

    if config.logging.backup_count < 0:
        raise ConfigError("Logging backup_count cannot be negative.")


def load_config(config_path: Optional[str | Path] = None) -> AppConfig:
    """Load configuration from a JSON file, falling back to sensible defaults.
    
    Args:
        config_path: Path to configuration file. Defaults to config/settings.json.
        
    Returns:
        AppConfig: Validated application configuration.
        
    Raises:
        ConfigError: If the file is invalid JSON or configuration validation fails.
    """
    path = Path(config_path) if config_path else DEFAULT_CONFIG_PATH
    
    if not path.is_file():
        logger.warning("Configuration file not found at %s. Using default settings.", path)
        config = AppConfig()
        validate_config(config)
        return config

    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise ConfigError(f"Failed to parse configuration file '{path}': {e}") from e
    except Exception as e:
        raise ConfigError(f"Error reading configuration file '{path}': {e}") from e

    ollama_data = data.get("ollama", {})
    agent_data = data.get("agent", {})
    logging_data = data.get("logging", {})
    process_data = data.get("process", {})

    config = AppConfig(
        ollama=OllamaConfig(
            base_url=ollama_data.get("base_url", "http://localhost:11434"),
            model=ollama_data.get("model", "qwen2.5:3b"),
            request_timeout=int(ollama_data.get("request_timeout", 60)),
            connect_timeout=int(ollama_data.get("connect_timeout", 5)),
        ),
        agent=AgentConfig(
            name=agent_data.get("name", "STARVA"),
            system_prompt=agent_data.get(
                "system_prompt",
                "You are STARVA, an intelligent, helpful, and concise local AI desktop "
                "assistant running completely offline on Windows. Answer questions clearly "
                "and assist the user with their tasks."
            ),
            max_history_turns=int(agent_data.get("max_history_turns", 20)),
        ),
        logging=LoggingConfig(
            level=str(logging_data.get("level", "INFO")).upper(),
            log_file=logging_data.get("log_file", "logs/starva.log"),
            max_bytes=int(logging_data.get("max_bytes", 10485760)),
            backup_count=int(logging_data.get("backup_count", 5)),
        ),
        process=ProcessConfig(
            pid_file=process_data.get("pid_file", "data/starva.pid"),
            state_file=process_data.get("state_file", "data/state.json"),
        ),
    )

    validate_config(config)
    return config


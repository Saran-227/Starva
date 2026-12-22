"""Configuration manager for STARVA."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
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
class VoiceConfig:
    """Voice recognition (STT), audio I/O, and speech synthesis (TTS) settings."""
    enabled: bool = True
    stt_engine: str = "faster-whisper"
    whisper_model: str = "base"
    stt_language: str = "auto"
    compute_device: str = "auto"
    mic_device_id: Optional[int] = None
    output_device_id: Optional[int] = None
    sample_rate: int = 16000
    silence_threshold: float = 0.015
    silence_duration: float = 1.5
    max_recording_duration: float = 30.0
    tts_engine: str = "piper"
    piper_model_path: str = "models/piper/en_US-lessac-medium.onnx"
    speech_speed: float = 1.0
    initial_prompt: str = (
        "STARVA, Open Spotify, Open Microsoft Edge, Open Google Chrome, "
        "Open Visual Studio Code, Open Windows Terminal, Open LinkedIn, "
        "Open Notepad, Open Calculator, Open File Explorer, Open Settings, "
        "Open Task Manager, kholo, chalao, band karo."
    )
    whisper_vad_filter: bool = False
    normalize_audio: bool = True
    enable_command_correction: bool = True


def _default_application_aliases() -> Dict[str, List[str]]:
    """Default Windows application aliases."""
    return {
        "vscode": ["code", "visual studio code", "vs code", "vscode"],
        "chrome": ["chrome", "google chrome"],
        "microsoft_edge": ["edge", "microsoft edge", "ms edge", "msedge"],
        "windows_terminal": ["windows terminal", "terminal", "wt"],
        "notepad": ["notepad", "text editor"],
        "calculator": ["calculator", "calc"],
        "explorer": ["explorer", "file explorer", "files"],
        "settings": ["settings", "windows settings"],
        "taskmgr": ["task manager", "taskmgr"],
        "powershell": ["powershell", "windows powershell"],
        "cmd": ["command prompt", "cmd"],
        "spotify": ["spotify"],
        "android_studio": ["android studio"],
        "pycharm": ["pycharm"],
        "linkedin": ["linkedin", "linked in"],
    }


@dataclass
class DesktopConfig:
    """Desktop control, file management, and safety settings (Phase 3)."""
    enabled: bool = True
    screenshot_dir: str = "data/screenshots"
    confirmation_timeout: int = 30
    require_confirmation_for_moderate: bool = False
    mouse_move_duration: float = 0.2
    mouse_failsafe: bool = True
    max_type_length: int = 500
    max_scroll_amount: int = 20
    allowed_directories: List[str] = field(default_factory=list)
    custom_application_paths: Dict[str, str] = field(default_factory=dict)
    application_aliases: Dict[str, List[str]] = field(default_factory=_default_application_aliases)


@dataclass
class BrowserConfig:
    """Browser automation settings (Phase 4)."""
    enabled: bool = True
    headless: bool = False
    default_timeout_ms: int = 15000
    screenshot_dir: str = "data/screenshots"
    blocked_domains: List[str] = field(default_factory=list)


@dataclass
class ResearchConfig:
    """Web research settings (Phase 4)."""
    enabled: bool = True
    provider: str = "duckduckgo"
    max_results: int = 5
    request_timeout: int = 15
    max_download_bytes: int = 2097152  # 2 MB


@dataclass
class CodingConfig:
    """Autonomous coding workspace settings (Phase 4)."""
    enabled: bool = True
    authorized_workspaces: List[str] = field(default_factory=list)
    backup_dir: str = "data/backups"
    max_file_bytes: int = 524288  # 512 KB


@dataclass
class ExecutionConfig:
    """Controlled command execution settings (Phase 4)."""
    enabled: bool = True
    default_timeout: int = 30
    max_output_chars: int = 8000
    cpp_compiler: str = ""


@dataclass
class PlannerConfig:
    """Task planner limits (Phase 4)."""
    max_steps: int = 8
    max_iterations: int = 12
    step_timeout: int = 60


@dataclass
class AppConfig:
    """Root configuration holding all sub-configurations."""
    ollama: OllamaConfig = field(default_factory=OllamaConfig)
    agent: AgentConfig = field(default_factory=AgentConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    process: ProcessConfig = field(default_factory=ProcessConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)
    desktop: DesktopConfig = field(default_factory=DesktopConfig)
    browser: BrowserConfig = field(default_factory=BrowserConfig)
    research: ResearchConfig = field(default_factory=ResearchConfig)
    coding: CodingConfig = field(default_factory=CodingConfig)
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    planner: PlannerConfig = field(default_factory=PlannerConfig)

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
            "voice": {
                "enabled": self.voice.enabled,
                "stt_engine": self.voice.stt_engine,
                "whisper_model": self.voice.whisper_model,
                "stt_language": self.voice.stt_language,
                "compute_device": self.voice.compute_device,
                "mic_device_id": self.voice.mic_device_id,
                "output_device_id": self.voice.output_device_id,
                "sample_rate": self.voice.sample_rate,
                "silence_threshold": self.voice.silence_threshold,
                "silence_duration": self.voice.silence_duration,
                "max_recording_duration": self.voice.max_recording_duration,
                "tts_engine": self.voice.tts_engine,
                "piper_model_path": self.voice.piper_model_path,
                "speech_speed": self.voice.speech_speed,
                "initial_prompt": self.voice.initial_prompt,
                "whisper_vad_filter": self.voice.whisper_vad_filter,
                "normalize_audio": self.voice.normalize_audio,
                "enable_command_correction": self.voice.enable_command_correction,
            },
            "desktop": {
                "enabled": self.desktop.enabled,
                "screenshot_dir": self.desktop.screenshot_dir,
                "confirmation_timeout": self.desktop.confirmation_timeout,
                "require_confirmation_for_moderate": self.desktop.require_confirmation_for_moderate,
                "mouse_move_duration": self.desktop.mouse_move_duration,
                "mouse_failsafe": self.desktop.mouse_failsafe,
                "max_type_length": self.desktop.max_type_length,
                "max_scroll_amount": self.desktop.max_scroll_amount,
                "allowed_directories": self.desktop.allowed_directories,
                "custom_application_paths": self.desktop.custom_application_paths,
                "application_aliases": self.desktop.application_aliases,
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

    # Voice validation
    valid_stt_engines = {"faster-whisper"}
    if config.voice.stt_engine.lower() not in valid_stt_engines:
        raise ConfigError(
            f"Unsupported stt_engine '{config.voice.stt_engine}'. Supported: {valid_stt_engines}"
        )

    valid_whisper_models = {"tiny", "tiny.en", "base", "base.en", "small", "small.en", "medium", "medium.en", "large-v2", "large-v3"}
    if not config.voice.whisper_model or config.voice.whisper_model.strip().lower() not in valid_whisper_models:
        raise ConfigError(
            f"Invalid whisper_model '{config.voice.whisper_model}'. Supported: {sorted(valid_whisper_models)}"
        )

    valid_compute_devices = {"auto", "cpu", "cuda"}
    if config.voice.compute_device.lower() not in valid_compute_devices:
        raise ConfigError(
            f"Invalid compute_device '{config.voice.compute_device}'. Must be one of {valid_compute_devices}"
        )

    if config.voice.sample_rate <= 0:
        raise ConfigError("Voice sample_rate must be a positive integer.")

    if config.voice.silence_threshold <= 0:
        raise ConfigError("Voice silence_threshold must be a positive float.")

    if config.voice.silence_duration <= 0:
        raise ConfigError("Voice silence_duration must be a positive float.")

    if config.voice.max_recording_duration <= 0:
        raise ConfigError("Voice max_recording_duration must be a positive float.")

    valid_tts_engines = {"piper"}
    if config.voice.tts_engine.lower() not in valid_tts_engines:
        raise ConfigError(
            f"Unsupported tts_engine '{config.voice.tts_engine}'. Supported: {valid_tts_engines}"
        )

    if not config.voice.piper_model_path or not config.voice.piper_model_path.strip():
        raise ConfigError("Voice piper_model_path cannot be empty.")

    if not (0.25 <= config.voice.speech_speed <= 3.0):
        raise ConfigError("Voice speech_speed must be between 0.25 and 3.0.")

    # Desktop validation
    if not config.desktop.screenshot_dir or not config.desktop.screenshot_dir.strip():
        raise ConfigError("Desktop screenshot_dir cannot be empty.")

    if config.desktop.confirmation_timeout <= 0:
        raise ConfigError("Desktop confirmation_timeout must be a positive integer.")

    if config.desktop.mouse_move_duration < 0:
        raise ConfigError("Desktop mouse_move_duration cannot be negative.")

    if config.desktop.max_type_length <= 0:
        raise ConfigError("Desktop max_type_length must be a positive integer.")

    if config.desktop.max_scroll_amount <= 0:
        raise ConfigError("Desktop max_scroll_amount must be a positive integer.")

    # Phase 4 validation
    if config.browser.default_timeout_ms <= 0:
        raise ConfigError("Browser default_timeout_ms must be a positive integer.")

    if config.research.max_results <= 0 or config.research.request_timeout <= 0:
        raise ConfigError("Research max_results and request_timeout must be positive.")

    if config.research.max_download_bytes <= 0:
        raise ConfigError("Research max_download_bytes must be positive.")

    if config.coding.max_file_bytes <= 0:
        raise ConfigError("Coding max_file_bytes must be positive.")

    if config.execution.default_timeout <= 0 or config.execution.max_output_chars <= 0:
        raise ConfigError("Execution default_timeout and max_output_chars must be positive.")

    if config.planner.max_steps <= 0 or config.planner.max_iterations <= 0 or config.planner.step_timeout <= 0:
        raise ConfigError("Planner max_steps, max_iterations, and step_timeout must be positive.")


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
    voice_data = data.get("voice", {})
    desktop_data = data.get("desktop", {})
    browser_data = data.get("browser", {})
    research_data = data.get("research", {})
    coding_data = data.get("coding", {})
    execution_data = data.get("execution", {})
    planner_data = data.get("planner", {})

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
        voice=VoiceConfig(
            enabled=bool(voice_data.get("enabled", True)),
            stt_engine=str(voice_data.get("stt_engine", "faster-whisper")).lower(),
            whisper_model=str(voice_data.get("whisper_model", "base")).strip().lower(),
            stt_language=str(voice_data.get("stt_language", "auto")).strip().lower(),
            compute_device=str(voice_data.get("compute_device", "auto")).strip().lower(),
            mic_device_id=voice_data.get("mic_device_id", None),
            output_device_id=voice_data.get("output_device_id", None),
            sample_rate=int(voice_data.get("sample_rate", 16000)),
            silence_threshold=float(voice_data.get("silence_threshold", 0.015)),
            silence_duration=float(voice_data.get("silence_duration", 1.5)),
            max_recording_duration=float(voice_data.get("max_recording_duration", 30.0)),
            tts_engine=str(voice_data.get("tts_engine", "piper")).lower(),
            piper_model_path=str(voice_data.get("piper_model_path", "models/piper/en_US-lessac-medium.onnx")),
            speech_speed=float(voice_data.get("speech_speed", 1.0)),
            initial_prompt=str(voice_data.get("initial_prompt", VoiceConfig.initial_prompt)),
            whisper_vad_filter=bool(voice_data.get("whisper_vad_filter", False)),
            normalize_audio=bool(voice_data.get("normalize_audio", True)),
            enable_command_correction=bool(voice_data.get("enable_command_correction", True)),
        ),
        desktop=DesktopConfig(
            enabled=bool(desktop_data.get("enabled", True)),
            screenshot_dir=str(desktop_data.get("screenshot_dir", "data/screenshots")),
            confirmation_timeout=int(desktop_data.get("confirmation_timeout", 30)),
            require_confirmation_for_moderate=bool(desktop_data.get("require_confirmation_for_moderate", False)),
            mouse_move_duration=float(desktop_data.get("mouse_move_duration", 0.2)),
            mouse_failsafe=bool(desktop_data.get("mouse_failsafe", True)),
            max_type_length=int(desktop_data.get("max_type_length", 500)),
            max_scroll_amount=int(desktop_data.get("max_scroll_amount", 20)),
            allowed_directories=list(desktop_data.get("allowed_directories", [])),
            custom_application_paths=dict(desktop_data.get("custom_application_paths", {})),
            application_aliases=dict(
                desktop_data.get("application_aliases", _default_application_aliases())
            ),
        ),
        browser=BrowserConfig(
            enabled=bool(browser_data.get("enabled", True)),
            headless=bool(browser_data.get("headless", False)),
            default_timeout_ms=int(browser_data.get("default_timeout_ms", 15000)),
            screenshot_dir=str(browser_data.get("screenshot_dir", "data/screenshots")),
            blocked_domains=list(browser_data.get("blocked_domains", [])),
        ),
        research=ResearchConfig(
            enabled=bool(research_data.get("enabled", True)),
            provider=str(research_data.get("provider", "duckduckgo")).strip().lower(),
            max_results=int(research_data.get("max_results", 5)),
            request_timeout=int(research_data.get("request_timeout", 15)),
            max_download_bytes=int(research_data.get("max_download_bytes", 2097152)),
        ),
        coding=CodingConfig(
            enabled=bool(coding_data.get("enabled", True)),
            authorized_workspaces=list(coding_data.get("authorized_workspaces", [])),
            backup_dir=str(coding_data.get("backup_dir", "data/backups")),
            max_file_bytes=int(coding_data.get("max_file_bytes", 524288)),
        ),
        execution=ExecutionConfig(
            enabled=bool(execution_data.get("enabled", True)),
            default_timeout=int(execution_data.get("default_timeout", 30)),
            max_output_chars=int(execution_data.get("max_output_chars", 8000)),
            cpp_compiler=str(execution_data.get("cpp_compiler", "")),
        ),
        planner=PlannerConfig(
            max_steps=int(planner_data.get("max_steps", 8)),
            max_iterations=int(planner_data.get("max_iterations", 12)),
            step_timeout=int(planner_data.get("step_timeout", 60)),
        ),
    )

    validate_config(config)
    return config


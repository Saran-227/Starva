"""Voice conversation pipeline controller for STARVA (half-duplex)."""

from __future__ import annotations

import logging
import os
import re
import signal
import sys
import threading
import time
from pathlib import Path
from typing import Any, Optional

try:
    import colorama
    from colorama import Fore, Style
    colorama.init(autoreset=True)
except ImportError:
    class _EmptyStyle:
        def __getattr__(self, name: str) -> str:
            return ""
    Fore = _EmptyStyle()
    Style = _EmptyStyle()

from starva.agent import StarvaAgent
from starva.brain import BrainError, OllamaBrain
from starva.config import AppConfig, load_config
from starva.state import AgentStatus, StateManager, setup_logging
from starva.voice.audio_input import AudioInput, MicrophoneError
from starva.voice.audio_output import AudioOutput, AudioOutputError
from starva.voice.command_corrector import CommandCorrector
from starva.voice.speech_to_text import SpeechToText, SpeechToTextError
from starva.voice.text_to_speech import (
    TextToSpeech,
    TextToSpeechError,
    VoiceModelNotFoundError,
)

logger = logging.getLogger("starva.voice")

STOP_VOICE_COMMANDS = {
    "starva stop listening",
    "starva shut down",
    "starva shutdown",
    "starva exit",
}


def normalize_voice_command(text: str) -> str:
    """Normalize transcribed text for safe voice-command matching."""
    cleaned = re.sub(r"[^\w\s]", "", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def is_stop_command(text: str) -> bool:
    """Return True if the utterance is a recognized voice stop/exit command."""
    normalized = normalize_voice_command(text)
    return normalized in STOP_VOICE_COMMANDS


class VoiceController:
    """Coordinates half-duplex voice interaction: Mic -> STT -> Agent -> TTS -> Speaker."""

    def __init__(
        self,
        config: Optional[AppConfig] = None,
        config_path: Optional[str | Path] = None,
        audio_input: Optional[AudioInput] = None,
        stt: Optional[SpeechToText] = None,
        tts: Optional[TextToSpeech] = None,
        audio_output: Optional[AudioOutput] = None,
        brain: Optional[OllamaBrain] = None,
        agent: Optional[StarvaAgent] = None,
        state_manager: Optional[StateManager] = None,
    ) -> None:
        self.config = config or load_config(config_path)
        self.pid = os.getpid()
        self._stop_event = threading.Event()
        self._running = False

        self.state_manager = state_manager or StateManager(
            state_file=self.config.process.state_file,
            pid_file=self.config.process.pid_file,
        )

        self.brain = brain or OllamaBrain(
            base_url=self.config.ollama.base_url,
            model=self.config.ollama.model,
            request_timeout=self.config.ollama.request_timeout,
            connect_timeout=self.config.ollama.connect_timeout,
        )

        self.agent = agent or StarvaAgent(
            brain=self.brain,
            system_prompt=self.config.agent.system_prompt,
            max_history_turns=self.config.agent.max_history_turns,
            name=self.config.agent.name,
            desktop_config=self.config.desktop,
            browser_config=self.config.browser,
            research_config=self.config.research,
            coding_config=self.config.coding,
            execution_config=self.config.execution,
            planner_config=self.config.planner,
        )

        v = self.config.voice
        self.audio_input = audio_input or AudioInput(
            device_id=v.mic_device_id,
            sample_rate=v.sample_rate,
            silence_threshold=v.silence_threshold,
            silence_duration=v.silence_duration,
            max_recording_duration=v.max_recording_duration,
            normalize_audio=v.normalize_audio,
        )
        self.stt = stt or SpeechToText(
            model_size=v.whisper_model,
            language=v.stt_language,
            compute_device=v.compute_device,
            initial_prompt=v.initial_prompt,
            vad_filter=v.whisper_vad_filter,
        )
        self.tts = tts or TextToSpeech(
            model_path=v.piper_model_path,
            speed=v.speech_speed,
        )
        self.audio_output = audio_output or AudioOutput(
            device_id=v.output_device_id,
        )
        self.command_corrector = CommandCorrector(self.config.desktop.application_aliases)
        self._pending_clarification_cmd: Optional[str] = None

    def _print_status(self, label: str, message: str, color: str = Fore.CYAN) -> None:
        print(f"{color}[{label}]{Style.RESET_ALL} {message}")

    def setup(self) -> bool:
        """Initialize logging, single-instance lock, audio, STT, TTS, and Ollama."""
        setup_logging(
            log_file=self.config.logging.log_file,
            level=self.config.logging.level,
            max_bytes=self.config.logging.max_bytes,
            backup_count=self.config.logging.backup_count,
            console=False,
        )

        if not self.config.voice.enabled:
            self._print_status("ERROR", "Voice mode is disabled in config/settings.json.", Fore.RED)
            return False

        # Prevent multiple voice controllers / STARVA instances running simultaneously
        existing_pid = self.state_manager.read_pid()
        if existing_pid is not None and existing_pid != self.pid:
            if self.state_manager.is_process_running(existing_pid):
                self._print_status(
                    "ERROR",
                    f"Another STARVA instance is already running (PID {existing_pid}). "
                    "Stop it first with 'python launcher.py stop'.",
                    Fore.RED,
                )
                return False
            self.state_manager.cleanup()

        self.state_manager.write_pid(self.pid)
        self.state_manager.save_state(
            status=AgentStatus.STARTING,
            pid=self.pid,
            model=self.config.ollama.model,
            details={"mode": "voice", "start_time": time.strftime("%Y-%m-%d %H:%M:%S")},
        )

        print(f"\n{Fore.CYAN}STARVA VOICE MODE{Style.RESET_ALL}\n")

        # 1. Initialize microphone
        self._print_status("STATUS", "Initializing microphone...")
        try:
            dev_info = self.audio_input.validate_device()
            logger.info("Microphone initialized: %s", dev_info.get("name", "default"))
        except MicrophoneError as e:
            self._print_status("ERROR", str(e), Fore.RED)
            logger.error("Microphone initialization failed: %s", e)
            return False

        # 2. Load Faster-Whisper
        self._print_status("STATUS", f"Loading Faster-Whisper ({self.config.voice.whisper_model})...")
        try:
            self.stt.load_model()
        except SpeechToTextError as e:
            self._print_status("ERROR", str(e), Fore.RED)
            logger.error("STT initialization failed: %s", e)
            return False

        # 3. Load Piper voice
        self._print_status("STATUS", "Loading Piper voice...")
        try:
            self.tts.load_model()
        except VoiceModelNotFoundError as e:
            self._print_status("ERROR", str(e), Fore.RED)
            logger.error("Piper voice model missing: %s", e)
            return False
        except TextToSpeechError as e:
            self._print_status("ERROR", str(e), Fore.RED)
            logger.error("TTS initialization failed: %s", e)
            return False

        # 4. Connect to Ollama
        self._print_status("STATUS", "Connecting to Ollama...")
        ready, msg = self.brain.verify_readiness()
        if not ready:
            self._print_status("ERROR", msg, Fore.RED)
            logger.error("Ollama readiness check failed: %s", msg)
            return False

        self.state_manager.save_state(
            status=AgentStatus.RUNNING,
            pid=self.pid,
            model=self.config.ollama.model,
            details={"mode": "voice", "whisper_model": self.config.voice.whisper_model},
        )
        self._running = True
        self._stop_event.clear()
        self._print_status("READY", "STARVA is listening. (Say 'STARVA, stop listening' or press Ctrl+C to exit)", Fore.GREEN)
        return True

    def process_one_turn(self) -> bool:
        """Execute a single half-duplex listen -> transcribe -> think -> speak cycle.

        Returns:
            True to continue the voice loop, False if a stop command or stop_event occurred.
        """
        if self._stop_event.is_set() or not self._running:
            return False

        # Step 1: Listen & Capture (mic is opened only here and closed in finally)
        self._print_status("STATUS", "Listening...")
        try:
            audio = self.audio_input.record_utterance(
                stop_event=self._stop_event,
                on_speech_start=lambda: self._print_status("STATUS", "Recording...", Fore.YELLOW),
            )
        except MicrophoneError as e:
            self._print_status("ERROR", f"Microphone error: {e}", Fore.RED)
            logger.error("Microphone error during capture: %s", e)
            time.sleep(0.5)
            return not self._stop_event.is_set()

        if self._stop_event.is_set():
            return False

        if audio is None or audio.size == 0:
            return True

        # Step 2: Transcribe
        self._print_status("STATUS", "Transcribing...")
        try:
            result = self.stt.transcribe(audio)
        except SpeechToTextError as e:
            self._print_status("ERROR", f"Transcription failed: {e}", Fore.RED)
            return True

        user_text = result.text.strip()
        if not user_text:
            return True

        print(f"{Fore.BLUE}YOU:{Style.RESET_ALL} {user_text}")
        logger.info("Voice user utterance (%s): %s", result.language or "unknown", user_text[:80])

        # Step 3: Voice commands check
        if is_stop_command(user_text):
            self._print_status("SHUTDOWN", "Stop command recognized. Shutting down voice mode...", Fore.YELLOW)
            self.speak_response("Goodbye! Stopping voice mode.")
            self._running = False
            self._stop_event.set()
            return False

        # Step 3b: Pending clarification handling ("Did you mean Spotify?" -> "Yes")
        if self._pending_clarification_cmd is not None:
            norm_reply = re.sub(r"[^\w\s]", "", user_text.lower()).strip()
            if norm_reply in {"yes", "yeah", "yep", "correct", "sure", "ok", "okay", "haan", "ha"}:
                user_text = self._pending_clarification_cmd
                self._pending_clarification_cmd = None
                logger.info("Clarification accepted; executing '%s'", user_text)
            elif norm_reply in {"no", "nope", "cancel", "nahi", "nah"}:
                self._pending_clarification_cmd = None
                self.speak_response("Okay, cancelled.")
                return not self._stop_event.is_set()
            else:
                self._pending_clarification_cmd = None

        # Step 3c: Command-aware STT correction
        if self.config.voice.enable_command_correction:
            corr = self.command_corrector.correct(user_text)
            if corr.needs_clarification:
                self._pending_clarification_cmd = corr.corrected_text
                logger.info(
                    "Uncertain command '%s' -> suggested '%s' (conf=%.2f); asking clarification.",
                    corr.original_text,
                    corr.corrected_text,
                    corr.confidence,
                )
                print(f"{Fore.GREEN}STARVA:{Style.RESET_ALL} {corr.clarification_prompt}")
                self.speak_response(corr.clarification_prompt)
                return not self._stop_event.is_set()
            if corr.was_corrected:
                logger.info(
                    "Corrected command: '%s' -> '%s' (conf=%.2f)",
                    corr.original_text,
                    corr.corrected_text,
                    corr.confidence,
                )
                user_text = corr.corrected_text

        # Step 4: Think (existing StarvaAgent + Ollama)
        self._print_status("STATUS", "Thinking...")
        try:
            response = self.agent.ask(user_text, stream=False)
            assert isinstance(response, str)
        except BrainError as e:
            self._print_status("ERROR", f"AI Brain error: {e}", Fore.RED)
            return True
        except Exception as e:
            logger.exception("Unexpected agent error: %s", e)
            self._print_status("ERROR", f"Unexpected error: {e}", Fore.RED)
            return True

        print(f"{Fore.GREEN}STARVA:{Style.RESET_ALL} {response}")

        # Step 5: Speak (mic is closed; half-duplex prevents self-hearing)
        self.speak_response(response)
        return not self._stop_event.is_set()

    def speak_response(self, text: str) -> None:
        """Synthesize and play spoken response while microphone is closed."""
        if not text or not text.strip():
            return

        # Guarantee mic stream is closed before playback
        self.audio_input.close()

        self._print_status("STATUS", "Speaking...", Fore.MAGENTA)
        try:
            synthesized = self.tts.synthesize(text)
            if synthesized.audio.size > 0:
                self.audio_output.play(
                    synthesized.audio,
                    synthesized.sample_rate,
                    stop_event=self._stop_event,
                )
        except (TextToSpeechError, AudioOutputError) as e:
            self._print_status("ERROR", f"Speech output error: {e}", Fore.RED)
            logger.error("Speech output error: %s", e)

    def _handle_signal(self, signum: int, frame: Any) -> None:
        """Handle SIGINT / SIGTERM gracefully."""
        sig_name = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        logger.info("VoiceController received signal %s. Stopping...", sig_name)
        self.stop()

    def stop(self) -> None:
        """Signal the voice loop to stop and interrupt active audio I/O."""
        self._running = False
        self._stop_event.set()
        self.audio_output.stop()
        self.audio_input.close()

    def run(self) -> int:
        """Run the continuous half-duplex voice interaction loop."""
        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)

        if not self.setup():
            self.cleanup()
            return 1

        try:
            while self._running and not self._stop_event.is_set():
                if not self.process_one_turn():
                    break
        except KeyboardInterrupt:
            self._print_status("SHUTDOWN", "Interrupted by user.", Fore.YELLOW)
        finally:
            self.cleanup()

        return 0

    def cleanup(self) -> None:
        """Release all audio resources, models, browser session, and runtime state."""
        self._running = False
        self._stop_event.set()
        self.audio_output.stop()
        self.audio_input.close()
        self.stt.unload()
        self.tts.unload()
        if hasattr(self.agent, "close"):
            self.agent.close()
        self.state_manager.cleanup()
        self._print_status("SHUTDOWN", "Voice resources released. STARVA stopped cleanly.", Fore.GREEN)
        logger.info("VoiceController cleaned up and stopped (PID: %d).", self.pid)

"""Regression tests for Phase 4.1 Voice Recognition, Command Correction, and Windows App Discovery."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from starva.agent import StarvaAgent
from starva.brain import OllamaBrain
from starva.config import AppConfig, load_config
from starva.tools.application_control import (
    ApplicationControl,
    _lookup_start_menu_shortcut,
    _lookup_windows_registry_app_path,
)
from starva.voice.audio_input import AudioInput
from starva.voice.command_corrector import CommandCorrector
from starva.voice.speech_to_text import SpeechToText, TranscriptionResult
from starva.voice.text_to_speech import SynthesizedAudio, TextToSpeech
from starva.voice.audio_output import AudioOutput
from starva.voice.voice_controller import VoiceController


class TestCommandCorrector:
    """Tests for context-aware STT command correction and Hinglish support."""

    def setup_method(self):
        cfg = AppConfig()
        self.corrector = CommandCorrector(cfg.desktop.application_aliases)

    def test_spotify_misrecognition_asks_clarification(self):
        res = self.corrector.correct("Open 45.")
        assert res.was_corrected is True
        assert res.suggested_app == "Spotify"
        assert res.corrected_text == "Open Spotify."
        assert res.needs_clarification is True
        assert res.clarification_prompt == "Did you mean Spotify?"
        assert res.original_text == "Open 45."

    def test_linkedin_misrecognition_corrected_cleanly(self):
        res = self.corrector.correct("OPEN LINK DIN.")
        assert res.was_corrected is True
        assert res.suggested_app == "LinkedIn"
        assert res.corrected_text == "Open LinkedIn."
        assert res.needs_clarification is False

    def test_microsoft_edge_and_aliases(self):
        for phrase in ("Open Edge.", "Open Microsoft Edge.", "Launch MS Edge"):
            res = self.corrector.correct(phrase)
            assert res.suggested_app == "Microsoft Edge"
            assert res.needs_clarification is False

        res_wt = self.corrector.correct("Start Windows Terminal")
        assert res_wt.suggested_app == "Windows Terminal"
        assert res_wt.needs_clarification is False

        res_vsc = self.corrector.correct("Start VS Code")
        assert res_vsc.suggested_app == "Visual Studio Code"
        assert res_vsc.needs_clarification is False

    def test_hinglish_commands(self):
        res_open = self.corrector.correct("Spotify kholo")
        assert res_open.corrected_text == "Open Spotify."
        assert res_open.needs_clarification is False

        res_edge = self.corrector.correct("Microsoft Edge chalao")
        assert res_edge.corrected_text == "Open Microsoft Edge."
        assert res_edge.needs_clarification is False

        # Close command must be cautious if fuzzy/uncertain
        res_close = self.corrector.correct("45 band karo")
        assert res_close.corrected_text == "Close Spotify."
        assert res_close.needs_clarification is True

    def test_ordinary_conversation_not_modified(self):
        sentence = "I think 45 is a nice number in math."
        res = self.corrector.correct(sentence)
        assert res.was_corrected is False
        assert res.corrected_text == sentence
        assert res.needs_clarification is False


class TestVoiceControllerClarificationFlow:
    """Tests for 'Did you mean Spotify?' -> 'Yes' conversational flow."""

    def test_clarification_yes_executes_corrected_command(self, tmp_path):
        cfg = AppConfig()
        cfg.process.pid_file = str(tmp_path / "starva.pid")
        cfg.process.state_file = str(tmp_path / "state.json")

        mock_audio_in = MagicMock(spec=AudioInput)
        mock_audio_in.record_utterance.return_value = np.full(1600, 0.1, dtype=np.float32)

        mock_stt = MagicMock(spec=SpeechToText)
        mock_stt.transcribe.side_effect = [
            TranscriptionResult(text="Open 45.", language="en"),
            TranscriptionResult(text="Yes.", language="en"),
        ]

        mock_brain = MagicMock(spec=OllamaBrain)
        mock_brain.chat.return_value = "Opened Spotify."
        agent = StarvaAgent(brain=mock_brain)

        mock_tts = MagicMock(spec=TextToSpeech)
        mock_tts.synthesize.return_value = SynthesizedAudio(
            audio=np.full(500, 0.1, dtype=np.float32),
            sample_rate=22050,
        )
        mock_audio_out = MagicMock(spec=AudioOutput)

        vc = VoiceController(
            config=cfg,
            audio_input=mock_audio_in,
            stt=mock_stt,
            tts=mock_tts,
            audio_output=mock_audio_out,
            brain=mock_brain,
            agent=agent,
        )
        vc._running = True

        # Turn 1: "Open 45." -> asks "Did you mean Spotify?" without calling agent
        assert vc.process_one_turn() is True
        mock_brain.chat.assert_not_called()
        assert vc._pending_clarification_cmd == "Open Spotify."

        # Turn 2: "Yes." -> forwards "Open Spotify." to agent
        assert vc.process_one_turn() is True
        mock_brain.chat.assert_called_once()
        assert agent.get_history()[-2]["content"] == "Open Spotify."


class TestSTTAndAudioImprovements:
    """Tests for initial_prompt forwarding and quiet mic audio normalization."""

    def test_stt_passes_initial_prompt_and_hinglish_language(self):
        stt = SpeechToText(
            model_size="small",
            language="hinglish",
            compute_device="cpu",
            initial_prompt="STARVA, Open Spotify, Open Microsoft Edge",
            vad_filter=False,
        )
        assert stt.whisper_language is None

        mock_model = MagicMock()
        mock_model.transcribe.return_value = (
            [SimpleNamespace(text="Open Spotify")],
            SimpleNamespace(language="en", language_probability=0.95),
        )
        stt._model = mock_model

        res = stt.transcribe(np.full(8000, 0.1, dtype=np.float32))
        assert res.text == "Open Spotify"
        call_kwargs = mock_model.transcribe.call_args.kwargs
        assert call_kwargs["initial_prompt"] == "STARVA, Open Spotify, Open Microsoft Edge"
        assert call_kwargs["vad_filter"] is False

    @patch("starva.voice.audio_input.sd.InputStream")
    @patch("starva.voice.audio_input.sd.query_devices")
    def test_audio_input_normalizes_quiet_speech(self, mock_query, mock_stream_cls):
        mock_query.return_value = {"name": "Mic", "max_input_channels": 1}
        quiet_speech = np.full((1600, 1), 0.03, dtype=np.float32)
        silence = np.zeros((1600, 1), dtype=np.float32)

        mock_stream = MagicMock()
        mock_stream.active = True
        mock_stream.read.side_effect = [
            (quiet_speech, False),
            (quiet_speech, False),
            (quiet_speech, False),
            (silence, False),
            (silence, False),
        ]
        mock_stream_cls.return_value = mock_stream

        audio_in = AudioInput(
            sample_rate=16000,
            chunk_duration=0.1,
            silence_threshold=0.015,
            silence_duration=0.2,
            normalize_audio=True,
        )
        captured = audio_in.record_utterance()
        assert captured is not None
        assert float(np.max(np.abs(captured))) > 0.15


class TestWindowsApplicationDiscovery:
    """Tests for Microsoft Edge, Windows Terminal, LinkedIn, Start Menu, and security."""

    def test_aliases_resolve_edge_terminal_linkedin_and_reject_unknown(self):
        cfg = AppConfig()
        ctrl = ApplicationControl(aliases=cfg.desktop.application_aliases)
        assert ctrl.resolve_alias("Edge") == "microsoft_edge"
        assert ctrl.resolve_alias("Microsoft Edge") == "microsoft_edge"
        assert ctrl.resolve_alias("Windows Terminal") == "windows_terminal"
        assert ctrl.resolve_alias("LinkedIn") == "linkedin"
        assert ctrl.resolve_alias("powershell.exe -enc abc") is None

    def test_find_executable_uses_registry_and_start_menu_fallback(self, tmp_path):
        fake_lnk = tmp_path / "Spotify.lnk"
        fake_lnk.write_text("shortcut", encoding="utf-8")

        ctrl = ApplicationControl(aliases={"spotify": ["spotify"]})
        with patch("starva.tools.application_control.shutil.which", return_value=None), \
             patch("starva.tools.application_control._lookup_windows_registry_app_path", return_value=None), \
             patch("starva.tools.application_control._common_windows_install_paths", return_value={}), \
             patch("starva.tools.application_control._lookup_start_menu_shortcut", return_value=str(fake_lnk)):
            assert ctrl.find_executable("spotify") == str(fake_lnk)

    def test_open_unknown_app_blocked(self):
        cfg = AppConfig()
        ctrl = ApplicationControl(aliases=cfg.desktop.application_aliases)
        res = ctrl.open_application("malicious_unknown_binary")
        assert res.success is False
        assert "Unknown application" in res.message

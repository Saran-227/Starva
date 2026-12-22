"""Unit tests for Phase 2 Voice Recognition, Speech Synthesis, and Pipeline."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from starva.agent import StarvaAgent
from starva.brain import OllamaBrain
from starva.cli import build_parser
from starva.config import AppConfig, ConfigError, load_config, validate_config
from starva.state import StateManager
from starva.voice.audio_input import AudioInput, MicrophoneError
from starva.voice.audio_output import AudioOutput, AudioOutputError
from starva.voice.speech_to_text import SpeechToText, SpeechToTextError, TranscriptionResult
from starva.voice.text_to_speech import (
    SynthesizedAudio,
    TextToSpeech,
    VoiceModelNotFoundError,
)
from starva.voice.vad import VoiceActivityDetector
from starva.voice.voice_controller import (
    VoiceController,
    is_stop_command,
    normalize_voice_command,
)


class TestVoiceConfig:
    """Tests for VoiceConfig validation and JSON loading."""

    def test_default_voice_config_valid(self):
        cfg = AppConfig()
        validate_config(cfg)
        assert cfg.voice.enabled is True
        assert cfg.voice.stt_engine == "faster-whisper"
        assert cfg.voice.whisper_model == "base"
        assert cfg.voice.stt_language == "auto"
        assert cfg.voice.sample_rate == 16000
        assert cfg.voice.tts_engine == "piper"
        assert cfg.voice.speech_speed == 1.0

    def test_load_voice_config_from_json(self, tmp_path):
        cfg_file = tmp_path / "settings.json"
        data = {
            "voice": {
                "enabled": True,
                "stt_engine": "faster-whisper",
                "whisper_model": "small",
                "stt_language": "hi",
                "compute_device": "cpu",
                "mic_device_id": 2,
                "output_device_id": 4,
                "sample_rate": 16000,
                "silence_threshold": 0.02,
                "silence_duration": 2.0,
                "max_recording_duration": 25.0,
                "tts_engine": "piper",
                "piper_model_path": "models/piper/hi_IN-rohan-medium.onnx",
                "speech_speed": 1.15,
            }
        }
        cfg_file.write_text(json.dumps(data), encoding="utf-8")
        cfg = load_config(cfg_file)
        assert cfg.voice.whisper_model == "small"
        assert cfg.voice.stt_language == "hi"
        assert cfg.voice.compute_device == "cpu"
        assert cfg.voice.mic_device_id == 2
        assert cfg.voice.output_device_id == 4
        assert cfg.voice.silence_duration == 2.0
        assert cfg.voice.speech_speed == 1.15

    def test_invalid_whisper_model_raises(self):
        cfg = AppConfig()
        cfg.voice.whisper_model = "invalid-size"
        with pytest.raises(ConfigError, match="Invalid whisper_model"):
            validate_config(cfg)

    def test_invalid_compute_device_raises(self):
        cfg = AppConfig()
        cfg.voice.compute_device = "tpu"
        with pytest.raises(ConfigError, match="Invalid compute_device"):
            validate_config(cfg)

    def test_invalid_sample_rate_raises(self):
        cfg = AppConfig()
        cfg.voice.sample_rate = 0
        with pytest.raises(ConfigError, match="sample_rate"):
            validate_config(cfg)

    def test_invalid_speech_speed_raises(self):
        cfg = AppConfig()
        cfg.voice.speech_speed = 5.0
        with pytest.raises(ConfigError, match="speech_speed"):
            validate_config(cfg)

    def test_invalid_tts_engine_raises(self):
        cfg = AppConfig()
        cfg.voice.tts_engine = "elevenlabs"
        with pytest.raises(ConfigError, match="Unsupported tts_engine"):
            validate_config(cfg)


class TestVAD:
    """Tests for VoiceActivityDetector silence and speech detection."""

    def test_silence_only_does_not_trigger_stop(self):
        vad = VoiceActivityDetector(
            sample_rate=16000,
            silence_threshold=0.02,
            silence_duration=0.5,
            min_speech_duration=0.2,
        )
        silent = np.zeros(1600, dtype=np.float32)  # 0.1s
        for _ in range(10):
            assert vad.process_chunk(silent) is False
        assert vad.speech_detected is False
        assert vad.has_valid_speech() is False

    def test_speech_followed_by_silence_triggers_stop(self):
        vad = VoiceActivityDetector(
            sample_rate=16000,
            silence_threshold=0.02,
            silence_duration=0.3,
            min_speech_duration=0.2,
        )
        speech = np.full(1600, 0.1, dtype=np.float32)  # 0.1s loud
        silent = np.zeros(1600, dtype=np.float32)  # 0.1s quiet

        # 0.3s of speech
        for _ in range(3):
            assert vad.process_chunk(speech) is False
        assert vad.speech_detected is True
        assert vad.has_valid_speech() is True

        # 0.2s silence -> not yet stopped
        assert vad.process_chunk(silent) is False
        assert vad.process_chunk(silent) is False
        # 0.3s silence -> stops
        assert vad.process_chunk(silent) is True

    def test_brief_click_not_valid_speech(self):
        vad = VoiceActivityDetector(
            sample_rate=16000,
            silence_threshold=0.02,
            silence_duration=0.2,
            min_speech_duration=0.3,
        )
        click = np.full(800, 0.2, dtype=np.float32)  # 0.05s
        silent = np.zeros(3200, dtype=np.float32)  # 0.2s
        vad.process_chunk(click)
        vad.process_chunk(silent)
        assert vad.should_stop() is True
        assert vad.has_valid_speech() is False


class TestAudioInput:
    """Tests for AudioInput microphone capture using mocked sounddevice."""

    @patch("starva.voice.audio_input.sd.query_devices")
    def test_list_input_devices(self, mock_query):
        mock_query.return_value = [
            {"name": "Built-in Mic", "max_input_channels": 2, "default_samplerate": 48000},
            {"name": "Speakers", "max_input_channels": 0, "default_samplerate": 48000},
        ]
        devices = AudioInput.list_input_devices()
        assert len(devices) == 1
        assert devices[0]["name"] == "Built-in Mic"

    @patch("starva.voice.audio_input.sd.query_devices")
    def test_missing_microphone_raises(self, mock_query):
        mock_query.side_effect = RuntimeError("No default input device")
        audio_in = AudioInput(device_id=99)
        with pytest.raises(MicrophoneError, match="Microphone device unavailable"):
            audio_in.validate_device()

    @patch("starva.voice.audio_input.sd.InputStream")
    @patch("starva.voice.audio_input.sd.query_devices")
    def test_record_utterance_captures_and_closes_stream(self, mock_query, mock_stream_cls):
        mock_query.return_value = {"name": "Test Mic", "max_input_channels": 1}

        speech = np.full((1600, 1), 0.1, dtype=np.float32)
        silence = np.zeros((1600, 1), dtype=np.float32)

        mock_stream = MagicMock()
        mock_stream.active = True
        # 4 speech chunks (0.4s) + 3 silence chunks (0.3s)
        mock_stream.read.side_effect = [
            (speech, False),
            (speech, False),
            (speech, False),
            (speech, False),
            (silence, False),
            (silence, False),
            (silence, False),
        ]
        mock_stream_cls.return_value = mock_stream

        audio_in = AudioInput(
            sample_rate=16000,
            chunk_duration=0.1,
            silence_threshold=0.02,
            silence_duration=0.3,
        )
        captured = audio_in.record_utterance()

        assert captured is not None
        assert captured.dtype == np.float32
        assert captured.shape[0] == 7 * 1600
        mock_stream.stop.assert_called_once()
        mock_stream.close.assert_called_once()
        assert audio_in._stream is None


class TestSpeechToText:
    """Tests for SpeechToText (Faster-Whisper) using mocks."""

    def test_whisper_language_auto_returns_none(self):
        stt = SpeechToText(model_size="base", language="auto")
        assert stt.whisper_language is None

        stt_hi = SpeechToText(model_size="base", language="hi")
        assert stt_hi.whisper_language == "hi"

    def test_empty_audio_returns_empty_result_without_loading_model(self):
        stt = SpeechToText()
        res = stt.transcribe(np.array([], dtype=np.float32))
        assert res.text == ""
        assert stt.is_loaded is False

    def test_transcribe_with_mock_model(self):
        stt = SpeechToText(model_size="tiny", language="auto", compute_device="cpu")
        mock_model = MagicMock()
        mock_model.transcribe.return_value = (
            [SimpleNamespace(text=" Hello STARVA "), SimpleNamespace(text="how are you ")],
            SimpleNamespace(language="en", language_probability=0.98),
        )
        stt._model = mock_model

        audio = np.full(16000, 0.1, dtype=np.float32)
        res = stt.transcribe(audio)
        assert res.text == "Hello STARVA how are you"
        assert res.language == "en"
        assert res.language_probability == pytest.approx(0.98)

    def test_load_model_reused_across_calls(self):
        with patch("faster_whisper.WhisperModel") as mock_cls:
            mock_instance = MagicMock()
            mock_instance.transcribe.return_value = (
                [SimpleNamespace(text="test")],
                SimpleNamespace(language="en", language_probability=0.9),
            )
            mock_cls.return_value = mock_instance

            stt = SpeechToText(model_size="tiny", compute_device="cpu")
            audio = np.full(8000, 0.1, dtype=np.float32)
            stt.transcribe(audio)
            stt.transcribe(audio)
            mock_cls.assert_called_once()


class TestTextToSpeech:
    """Tests for TextToSpeech (Piper) using mocks."""

    def test_missing_voice_model_raises_helpful_error(self, tmp_path):
        tts = TextToSpeech(model_path=tmp_path / "missing.onnx")
        with pytest.raises(VoiceModelNotFoundError, match="download_voices"):
            tts.load_model()

    def test_synthesize_with_mock_piper_voice(self, tmp_path):
        onnx_file = tmp_path / "en_US-lessac-medium.onnx"
        json_file = tmp_path / "en_US-lessac-medium.onnx.json"
        onnx_file.write_bytes(b"fake-onnx")
        json_file.write_text("{}", encoding="utf-8")

        fake_chunk = SimpleNamespace(
            sample_rate=22050,
            audio_float_array=np.full(1000, 0.2, dtype=np.float32),
        )
        mock_voice = MagicMock()
        mock_voice.synthesize.return_value = [fake_chunk, fake_chunk]

        with patch("piper_tts.PiperVoice.load", return_value=mock_voice) as mock_load:
            tts = TextToSpeech(model_path=onnx_file, speed=1.25)
            result = tts.synthesize("Hello world")

            mock_load.assert_called_once()
            assert result.sample_rate == 22050
            assert result.audio.shape == (2000,)
            # Verify length_scale = 1.0 / 1.25 = 0.8
            syn_cfg = mock_voice.synthesize.call_args.kwargs["syn_config"]
            assert syn_cfg.length_scale == pytest.approx(0.8)


class TestAudioOutput:
    """Tests for AudioOutput speaker playback."""

    @patch("starva.voice.audio_output.sd.stop")
    @patch("starva.voice.audio_output.sd.wait")
    @patch("starva.voice.audio_output.sd.play")
    def test_play_and_stop(self, mock_play, mock_wait, mock_stop):
        out = AudioOutput(device_id=3)
        audio = np.zeros(2205, dtype=np.float32)  # 0.1s
        out.play(audio, sample_rate=22050)
        mock_play.assert_called_once()
        mock_stop.assert_called()
        assert out.is_playing is False

    @patch("starva.voice.audio_output.sd.stop")
    @patch("starva.voice.audio_output.sd.play")
    def test_play_interruptible_via_stop_event(self, mock_play, mock_stop):
        out = AudioOutput()
        stop_ev = threading.Event()
        stop_ev.set()
        audio = np.zeros(22050, dtype=np.float32)
        out.play(audio, sample_rate=22050, stop_event=stop_ev)
        mock_stop.assert_called()


class TestVoiceController:
    """Tests for half-duplex VoiceController pipeline and voice commands."""

    def test_voice_command_matching(self):
        assert is_stop_command("STARVA, stop listening.") is True
        assert is_stop_command("Starva shut down!") is True
        assert is_stop_command("starva, exit") is True
        assert is_stop_command("What is the weather today?") is False
        assert normalize_voice_command("  STARVA,  Stop   Listening! ") == "starva stop listening"

    def test_half_duplex_pipeline_turn_and_agent_integration(self, tmp_path):
        cfg = AppConfig()
        cfg.process.pid_file = str(tmp_path / "starva.pid")
        cfg.process.state_file = str(tmp_path / "state.json")

        events = []

        mock_audio_in = MagicMock(spec=AudioInput)
        mock_audio_in.record_utterance.side_effect = lambda **kw: (
            events.append("mic_record") or np.full(1600, 0.1, dtype=np.float32)
        )
        mock_audio_in.close.side_effect = lambda: events.append("mic_close")

        mock_stt = MagicMock(spec=SpeechToText)
        mock_stt.transcribe.return_value = TranscriptionResult(text="Hello STARVA", language="en")

        mock_brain = MagicMock(spec=OllamaBrain)
        mock_brain.chat.return_value = "Hello! How can I help you?"
        agent = StarvaAgent(brain=mock_brain)

        mock_tts = MagicMock(spec=TextToSpeech)
        mock_tts.synthesize.return_value = SynthesizedAudio(
            audio=np.full(1000, 0.1, dtype=np.float32),
            sample_rate=22050,
        )

        mock_audio_out = MagicMock(spec=AudioOutput)
        mock_audio_out.play.side_effect = lambda *a, **kw: events.append("speaker_play")

        controller = VoiceController(
            config=cfg,
            audio_input=mock_audio_in,
            stt=mock_stt,
            tts=mock_tts,
            audio_output=mock_audio_out,
            brain=mock_brain,
            agent=agent,
        )
        controller._running = True

        should_continue = controller.process_one_turn()
        assert should_continue is True
        # Half-duplex invariant: mic_close happens before speaker_play
        assert events.index("mic_close") < events.index("speaker_play")
        assert agent.turn_count == 1
        assert agent.get_history()[-1]["content"] == "Hello! How can I help you?"

    def test_stop_voice_command_terminates_loop(self, tmp_path):
        cfg = AppConfig()
        cfg.process.pid_file = str(tmp_path / "starva.pid")
        cfg.process.state_file = str(tmp_path / "state.json")

        mock_audio_in = MagicMock(spec=AudioInput)
        mock_audio_in.record_utterance.return_value = np.full(1600, 0.1, dtype=np.float32)

        mock_stt = MagicMock(spec=SpeechToText)
        mock_stt.transcribe.return_value = TranscriptionResult(text="STARVA, stop listening.", language="en")

        mock_tts = MagicMock(spec=TextToSpeech)
        mock_tts.synthesize.return_value = SynthesizedAudio(
            audio=np.full(500, 0.1, dtype=np.float32),
            sample_rate=22050,
        )
        mock_audio_out = MagicMock(spec=AudioOutput)
        mock_brain = MagicMock(spec=OllamaBrain)

        controller = VoiceController(
            config=cfg,
            audio_input=mock_audio_in,
            stt=mock_stt,
            tts=mock_tts,
            audio_output=mock_audio_out,
            brain=mock_brain,
        )
        controller._running = True

        should_continue = controller.process_one_turn()
        assert should_continue is False
        assert controller._running is False
        mock_brain.chat.assert_not_called()

    def test_empty_transcription_continues_without_calling_agent(self, tmp_path):
        cfg = AppConfig()
        cfg.process.pid_file = str(tmp_path / "starva.pid")
        cfg.process.state_file = str(tmp_path / "state.json")

        mock_audio_in = MagicMock(spec=AudioInput)
        mock_audio_in.record_utterance.return_value = np.full(1600, 0.1, dtype=np.float32)
        mock_stt = MagicMock(spec=SpeechToText)
        mock_stt.transcribe.return_value = TranscriptionResult(text="   ", language="en")
        mock_brain = MagicMock(spec=OllamaBrain)

        controller = VoiceController(
            config=cfg,
            audio_input=mock_audio_in,
            stt=mock_stt,
            brain=mock_brain,
        )
        controller._running = True

        assert controller.process_one_turn() is True
        mock_brain.chat.assert_not_called()

    def test_cli_voice_command_parser(self):
        parser = build_parser()
        args = parser.parse_args(["voice", "--model", "qwen2.5:3b", "--language", "hi", "--mic-id", "1"])
        assert args.command == "voice"
        assert args.model == "qwen2.5:3b"
        assert args.language == "hi"
        assert args.mic_id == 1

    def test_prevents_multiple_voice_controllers(self, tmp_path):
        cfg = AppConfig()
        cfg.process.pid_file = str(tmp_path / "starva.pid")
        cfg.process.state_file = str(tmp_path / "state.json")

        state_mgr = StateManager(cfg.process.state_file, cfg.process.pid_file)
        # Write another live PID (parent PID) to simulate active instance
        other_pid = os.getppid()
        state_mgr.write_pid(other_pid)

        with patch.object(state_mgr, "is_process_running", return_value=True):
            controller = VoiceController(config=cfg, state_manager=state_mgr)
            assert controller.setup() is False

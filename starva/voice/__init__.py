"""STARVA Voice Input, Speech Recognition, and Speech Synthesis (Phase 2)."""

from starva.voice.audio_input import AudioInput, MicrophoneError
from starva.voice.audio_output import AudioOutput, AudioOutputError
from starva.voice.command_corrector import CommandCorrector, CorrectionResult
from starva.voice.speech_to_text import SpeechToText, SpeechToTextError, TranscriptionResult
from starva.voice.text_to_speech import (
    SynthesizedAudio,
    TextToSpeech,
    TextToSpeechError,
    VoiceModelNotFoundError,
)
from starva.voice.vad import VoiceActivityDetector
from starva.voice.voice_controller import VoiceController, is_stop_command, normalize_voice_command

__all__ = [
    "AudioInput",
    "AudioOutput",
    "AudioOutputError",
    "CommandCorrector",
    "CorrectionResult",
    "MicrophoneError",
    "SpeechToText",
    "SpeechToTextError",
    "SynthesizedAudio",
    "TextToSpeech",
    "TextToSpeechError",
    "TranscriptionResult",
    "VoiceActivityDetector",
    "VoiceController",
    "VoiceModelNotFoundError",
    "is_stop_command",
    "normalize_voice_command",
]

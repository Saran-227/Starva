"""Offline Text-to-Speech (TTS) using Piper TTS for STARVA."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

import numpy as np
import soundfile as sf

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent.parent.parent


class TextToSpeechError(Exception):
    """Raised when TTS initialization or synthesis fails."""
    pass


class VoiceModelNotFoundError(TextToSpeechError):
    """Raised when the configured Piper voice model (.onnx) is missing."""
    pass


@dataclass
class SynthesizedAudio:
    """Container for synthesized speech audio."""
    audio: np.ndarray
    sample_rate: int


class TextToSpeech:
    """Manages local Piper TTS voice loading and speech synthesis.

    Supports English and is ready for Hindi or other Piper ONNX voice models
    by updating `model_path` in configuration.
    """

    def __init__(
        self,
        model_path: str | Path = "models/piper/en_US-lessac-medium.onnx",
        speed: float = 1.0,
        use_cuda: bool = False,
    ) -> None:
        raw_path = Path(model_path)
        self.model_path = raw_path if raw_path.is_absolute() else (BASE_DIR / raw_path)
        self.config_path = Path(f"{self.model_path}.json")
        self.speed = speed
        self.use_cuda = use_cuda
        self._voice = None

    @property
    def is_loaded(self) -> bool:
        """Return True if the Piper voice model is loaded."""
        return self._voice is not None

    def validate_model_files(self) -> None:
        """Verify that the .onnx voice model and its .onnx.json config exist."""
        if not self.model_path.is_file():
            model_name = self.model_path.stem
            download_dir = self.model_path.parent
            raise VoiceModelNotFoundError(
                f"Piper voice model not found at '{self.model_path}'.\n"
                f"Download it once using:\n"
                f"  python -m piper_tts.download_voices {model_name} --download-dir {download_dir}"
            )
        if not self.config_path.is_file():
            model_name = self.model_path.stem
            download_dir = self.model_path.parent
            raise VoiceModelNotFoundError(
                f"Piper voice config not found at '{self.config_path}'.\n"
                f"Download the complete voice model using:\n"
                f"  python -m piper_tts.download_voices {model_name} --download-dir {download_dir}"
            )

    def load_model(self) -> None:
        """Load the Piper voice model once into memory."""
        if self._voice is not None:
            return

        self.validate_model_files()

        try:
            from piper_tts import PiperVoice
        except ImportError as e:
            raise TextToSpeechError(
                "piper-tts is not installed. Run: pip install piper-tts"
            ) from e

        logger.info("Loading Piper TTS voice model from '%s'...", self.model_path)
        try:
            self._voice = PiperVoice.load(
                str(self.model_path),
                config_path=str(self.config_path),
                use_cuda=self.use_cuda,
            )
        except Exception as e:
            raise TextToSpeechError(f"Failed to load Piper voice model: {e}") from e

    def synthesize(self, text: str) -> SynthesizedAudio:
        """Synthesize text into a float32 NumPy audio array.

        Args:
            text: Spoken text to synthesize.

        Returns:
            SynthesizedAudio with 1D float32 array and sample rate.
        """
        cleaned = (text or "").strip()
        if not cleaned:
            return SynthesizedAudio(audio=np.array([], dtype=np.float32), sample_rate=22050)

        if self._voice is None:
            self.load_model()

        try:
            from piper_tts import SynthesisConfig
        except ImportError as e:
            raise TextToSpeechError("piper-tts is not installed.") from e

        # In Piper, length_scale < 1.0 speaks faster, > 1.0 speaks slower
        length_scale = 1.0 / max(0.25, min(self.speed, 3.0))
        syn_config = SynthesisConfig(length_scale=length_scale)

        chunks: List[np.ndarray] = []
        sample_rate = 22050

        try:
            assert self._voice is not None
            for chunk in self._voice.synthesize(cleaned, syn_config=syn_config):
                sample_rate = int(chunk.sample_rate)
                chunks.append(chunk.audio_float_array.astype(np.float32, copy=False))
        except Exception as e:
            logger.error("Piper synthesis failed: %s", e)
            raise TextToSpeechError(f"Speech synthesis failed: {e}") from e

        if not chunks:
            return SynthesizedAudio(audio=np.array([], dtype=np.float32), sample_rate=sample_rate)

        combined = np.concatenate(chunks).astype(np.float32, copy=False)
        return SynthesizedAudio(audio=combined, sample_rate=sample_rate)

    def synthesize_to_wav(self, text: str, output_path: str | Path) -> Path:
        """Synthesize text and write it to a WAV file."""
        result = self.synthesize(text)
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        sf.write(str(out), result.audio, result.sample_rate)
        return out

    def unload(self) -> None:
        """Release Piper voice model."""
        self._voice = None

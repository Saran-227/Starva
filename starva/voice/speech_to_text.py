"""Offline Speech-to-Text (STT) using Faster-Whisper for STARVA."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)


class SpeechToTextError(Exception):
    """Raised when speech-to-text initialization or transcription fails."""
    pass


@dataclass
class TranscriptionResult:
    """Result of a local speech-to-text transcription."""
    text: str
    language: Optional[str] = None
    language_probability: float = 0.0


class SpeechToText:
    """Manages local Faster-Whisper model loading and audio transcription.

    Loads the Whisper model once and reuses it across utterances.
    Supports English, Hindi, and automatic language detection.
    """

    def __init__(
        self,
        model_size: str = "base",
        language: Optional[str] = "auto",
        compute_device: str = "auto",
        initial_prompt: Optional[str] = None,
        vad_filter: bool = False,
    ) -> None:
        self.model_size = model_size.strip().lower()
        self.language = (language or "auto").strip().lower()
        self.compute_device = compute_device.strip().lower()
        self.initial_prompt = initial_prompt
        self.vad_filter = vad_filter
        self._model = None
        self._active_device: Optional[str] = None
        self._active_compute_type: Optional[str] = None

    @property
    def whisper_language(self) -> Optional[str]:
        """Return language code for Faster-Whisper, or None for auto-detection."""
        if not self.language or self.language in {"auto", "hinglish"}:
            return None
        return self.language

    @property
    def is_loaded(self) -> bool:
        """Return True if the Whisper model is currently loaded in memory."""
        return self._model is not None

    def _resolve_device_and_compute_type(self) -> Tuple[str, str]:
        """Determine target device ('cpu' or 'cuda') and compute_type."""
        if self.compute_device == "cpu":
            return "cpu", "int8"

        if self.compute_device == "cuda":
            return "cuda", "float16"

        # Auto-detection
        try:
            import ctranslate2
            if ctranslate2.get_cuda_device_count() > 0:
                return "cuda", "float16"
        except Exception:
            pass
        return "cpu", "int8"

    def load_model(self) -> None:
        """Load Faster-Whisper model into memory once."""
        if self._model is not None:
            return

        try:
            from faster_whisper import WhisperModel
        except ImportError as e:
            raise SpeechToTextError(
                "faster-whisper is not installed. Run: pip install faster-whisper"
            ) from e

        device, compute_type = self._resolve_device_and_compute_type()
        logger.info(
            "Loading Faster-Whisper model '%s' (device=%s, compute_type=%s)...",
            self.model_size,
            device,
            compute_type,
        )

        try:
            self._model = WhisperModel(
                self.model_size,
                device=device,
                compute_type=compute_type,
            )
            self._active_device = device
            self._active_compute_type = compute_type
        except Exception as e:
            if self.compute_device == "auto" and device == "cuda":
                logger.warning(
                    "CUDA Whisper initialization failed (%s). Falling back to CPU (int8).",
                    e,
                )
                try:
                    self._model = WhisperModel(
                        self.model_size,
                        device="cpu",
                        compute_type="int8",
                    )
                    self._active_device = "cpu"
                    self._active_compute_type = "int8"
                    return
                except Exception as cpu_err:
                    raise SpeechToTextError(
                        f"Failed to load Faster-Whisper model '{self.model_size}' on CPU: {cpu_err}"
                    ) from cpu_err
            raise SpeechToTextError(
                f"Failed to load Faster-Whisper model '{self.model_size}': {e}"
            ) from e

    def transcribe(self, audio: np.ndarray) -> TranscriptionResult:
        """Transcribe a 1D float32 audio array into clean text.

        Args:
            audio: 1D float32 NumPy array sampled at 16kHz.

        Returns:
            TranscriptionResult containing clean text and detected language.
        """
        if audio is None or audio.size == 0:
            return TranscriptionResult(text="", language=None, language_probability=0.0)

        if float(np.max(np.abs(audio))) < 1e-6:
            return TranscriptionResult(text="", language=None, language_probability=0.0)

        if self._model is None:
            self.load_model()

        audio_f32 = audio.astype(np.float32, copy=False)

        try:
            return self._run_transcribe(audio_f32)
        except Exception as e:
            # Handle late CUDA runtime DLL failures during first inference
            if self.compute_device == "auto" and self._active_device == "cuda":
                logger.warning(
                    "CUDA transcription failed (%s). Reloading Faster-Whisper on CPU (int8).",
                    e,
                )
                self._model = None
                self.compute_device = "cpu"
                self.load_model()
                return self._run_transcribe(audio_f32)
            logger.error("Transcription failed: %s", e)
            raise SpeechToTextError(f"Transcription error: {e}") from e

    def _run_transcribe(self, audio_f32: np.ndarray) -> TranscriptionResult:
        """Execute WhisperModel.transcribe and collect segments."""
        assert self._model is not None
        kwargs = {
            "language": self.whisper_language,
            "beam_size": 5,
            "vad_filter": self.vad_filter,
            "condition_on_previous_text": False,
        }
        if self.initial_prompt:
            kwargs["initial_prompt"] = self.initial_prompt

        segments, info = self._model.transcribe(audio_f32, **kwargs)
        text_parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        full_text = " ".join(text_parts).strip()

        detected_lang = getattr(info, "language", None)
        lang_prob = float(getattr(info, "language_probability", 0.0) or 0.0)

        return TranscriptionResult(
            text=full_text,
            language=detected_lang,
            language_probability=lang_prob,
        )

    def unload(self) -> None:
        """Release model reference."""
        self._model = None
        self._active_device = None
        self._active_compute_type = None

"""Voice Activity Detection (VAD) and silence detection for STARVA."""

from __future__ import annotations

import numpy as np


class VoiceActivityDetector:
    """Energy-based (RMS) Voice Activity Detector for utterance boundary detection.

    Tracks speech onset and trailing silence duration so recording stops
    automatically once the user finishes speaking.
    """

    def __init__(
        self,
        sample_rate: int = 16000,
        silence_threshold: float = 0.015,
        silence_duration: float = 1.5,
        min_speech_duration: float = 0.25,
    ) -> None:
        if sample_rate <= 0:
            raise ValueError("sample_rate must be positive")
        if silence_threshold <= 0:
            raise ValueError("silence_threshold must be positive")
        if silence_duration <= 0:
            raise ValueError("silence_duration must be positive")

        self.sample_rate = sample_rate
        self.silence_threshold = silence_threshold
        self.silence_duration = silence_duration
        self.min_speech_duration = min_speech_duration

        self._speech_detected = False
        self._speech_samples = 0
        self._trailing_silence_samples = 0
        self._total_samples = 0

    def reset(self) -> None:
        """Reset detector state for a new utterance."""
        self._speech_detected = False
        self._speech_samples = 0
        self._trailing_silence_samples = 0
        self._total_samples = 0

    @staticmethod
    def compute_rms(audio_chunk: np.ndarray) -> float:
        """Compute Root Mean Square (RMS) energy of an audio chunk."""
        if audio_chunk.size == 0:
            return 0.0
        arr = audio_chunk.astype(np.float32, copy=False)
        return float(np.sqrt(np.mean(np.square(arr))))

    def process_chunk(self, audio_chunk: np.ndarray) -> bool:
        """Process a single audio chunk and return True if utterance has ended.

        Args:
            audio_chunk: 1D or 2D numpy array of float32 audio samples.

        Returns:
            True if speech was detected and followed by `silence_duration` seconds
            of silence; False otherwise.
        """
        num_samples = int(audio_chunk.shape[0])
        if num_samples == 0:
            return False

        self._total_samples += num_samples
        rms = self.compute_rms(audio_chunk)

        if rms >= self.silence_threshold:
            self._speech_detected = True
            self._speech_samples += num_samples
            self._trailing_silence_samples = 0
        elif self._speech_detected:
            self._trailing_silence_samples += num_samples

        return self.should_stop()

    def should_stop(self) -> bool:
        """Return True if trailing silence after speech exceeds silence_duration."""
        if not self._speech_detected:
            return False
        silence_secs = self._trailing_silence_samples / self.sample_rate
        return silence_secs >= self.silence_duration

    def has_valid_speech(self) -> bool:
        """Return True if enough speech energy was captured to warrant transcription."""
        if not self._speech_detected:
            return False
        speech_secs = self._speech_samples / self.sample_rate
        return speech_secs >= self.min_speech_duration

    @property
    def speech_detected(self) -> bool:
        """Whether any speech above threshold has been observed."""
        return self._speech_detected

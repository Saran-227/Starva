"""Microphone audio capture for STARVA using sounddevice and NumPy."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional

import numpy as np
import sounddevice as sd

from starva.voice.vad import VoiceActivityDetector

logger = logging.getLogger(__name__)


class MicrophoneError(Exception):
    """Raised when microphone access, configuration, or capture fails."""
    pass


class AudioInput:
    """Manages half-duplex microphone recording with silence detection.

    Opens the microphone stream only during active capture and closes it
    immediately afterward so audio resources are never held unnecessarily.
    """

    def __init__(
        self,
        device_id: Optional[int] = None,
        sample_rate: int = 16000,
        channels: int = 1,
        chunk_duration: float = 0.1,
        silence_threshold: float = 0.015,
        silence_duration: float = 1.5,
        max_recording_duration: float = 30.0,
        normalize_audio: bool = True,
    ) -> None:
        self.device_id = device_id
        self.sample_rate = sample_rate
        self.channels = channels
        self.chunk_duration = chunk_duration
        self.chunk_size = max(1, int(sample_rate * chunk_duration))
        self.silence_threshold = silence_threshold
        self.silence_duration = silence_duration
        self.max_recording_duration = max_recording_duration
        self.normalize_audio = normalize_audio

        self._stream: Optional[sd.InputStream] = None
        self._vad = VoiceActivityDetector(
            sample_rate=sample_rate,
            silence_threshold=silence_threshold,
            silence_duration=silence_duration,
        )

    @staticmethod
    def list_input_devices() -> List[Dict[str, Any]]:
        """Return a list of available audio input devices."""
        try:
            devices = sd.query_devices()
        except Exception as e:
            raise MicrophoneError(f"Failed to query audio devices: {e}") from e

        input_devices: List[Dict[str, Any]] = []
        for idx, dev in enumerate(devices):
            if dev.get("max_input_channels", 0) > 0:
                input_devices.append({
                    "id": idx,
                    "name": dev.get("name", f"Device {idx}"),
                    "max_input_channels": dev.get("max_input_channels", 0),
                    "default_samplerate": dev.get("default_samplerate", 16000),
                })
        return input_devices

    def validate_device(self) -> Dict[str, Any]:
        """Verify that the configured or default microphone is available."""
        try:
            if self.device_id is not None:
                dev = sd.query_devices(self.device_id, kind="input")
            else:
                dev = sd.query_devices(kind="input")
        except Exception as e:
            raise MicrophoneError(
                f"Microphone device unavailable (device_id={self.device_id}): {e}"
            ) from e

        if not dev or dev.get("max_input_channels", 0) <= 0:
            raise MicrophoneError(
                f"Selected audio device (device_id={self.device_id}) has no input channels."
            )

        return dict(dev)

    def record_utterance(
        self,
        stop_event: Optional[threading.Event] = None,
        on_speech_start: Optional[Any] = None,
    ) -> Optional[np.ndarray]:
        """Capture a single spoken utterance until trailing silence or max duration.

        Args:
            stop_event: Optional threading.Event to abort capture early.
            on_speech_start: Optional zero-arg callback invoked when speech begins.

        Returns:
            1D float32 NumPy array of captured audio, or None if no speech detected
            or recording was aborted without valid speech.
        """
        self.validate_device()
        self._vad.reset()

        frames: List[np.ndarray] = []
        speech_notified = False
        start_time = time.monotonic()

        try:
            self._stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=self.channels,
                dtype="float32",
                device=self.device_id,
                blocksize=self.chunk_size,
            )
            self._stream.start()
            logger.debug("Microphone stream opened (device=%s, rate=%d).", self.device_id, self.sample_rate)

            while True:
                if stop_event is not None and stop_event.is_set():
                    logger.debug("Recording aborted by stop_event.")
                    break

                elapsed = time.monotonic() - start_time
                if elapsed >= self.max_recording_duration:
                    logger.debug("Max recording duration (%.1fs) reached.", self.max_recording_duration)
                    break

                data, overflowed = self._stream.read(self.chunk_size)
                if overflowed:
                    logger.warning("Audio input buffer overflowed.")

                mono_chunk = data[:, 0] if data.ndim > 1 else data
                frames.append(mono_chunk.copy())

                should_stop = self._vad.process_chunk(mono_chunk)
                if self._vad.speech_detected and not speech_notified:
                    speech_notified = True
                    if on_speech_start is not None:
                        try:
                            on_speech_start()
                        except Exception:
                            pass

                if should_stop:
                    logger.debug("Silence detected after speech; stopping capture.")
                    break

        except sd.PortAudioError as e:
            logger.error("Microphone stream error: %s", e)
            raise MicrophoneError(f"Microphone capture error: {e}") from e
        finally:
            self.close()

        if not frames or not self._vad.has_valid_speech():
            return None

        combined = np.concatenate(frames).astype(np.float32, copy=False)
        if self.normalize_audio:
            peak = float(np.max(np.abs(combined)))
            if 1e-4 < peak < 0.7:
                # Gently normalize quiet mic audio without clipping
                gain = min(0.85 / peak, 6.0)
                combined = np.clip(combined * gain, -1.0, 1.0).astype(np.float32, copy=False)
        return combined

    def close(self) -> None:
        """Stop and close the active microphone stream cleanly."""
        if self._stream is not None:
            try:
                if self._stream.active:
                    self._stream.stop()
            except Exception:
                pass
            try:
                self._stream.close()
            except Exception:
                pass
            finally:
                self._stream = None
                logger.debug("Microphone stream closed.")

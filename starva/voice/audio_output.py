"""Speaker audio playback for STARVA using sounddevice."""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Dict, List, Optional

import numpy as np
import sounddevice as sd

logger = logging.getLogger(__name__)


class AudioOutputError(Exception):
    """Raised when audio playback fails."""
    pass


class AudioOutput:
    """Manages interruptible audio playback through speakers."""

    def __init__(self, device_id: Optional[int] = None) -> None:
        self.device_id = device_id
        self._is_playing = False
        self._lock = threading.Lock()

    @staticmethod
    def list_output_devices() -> List[Dict[str, Any]]:
        """Return a list of available audio output devices."""
        try:
            devices = sd.query_devices()
        except Exception as e:
            raise AudioOutputError(f"Failed to query output devices: {e}") from e

        output_devices: List[Dict[str, Any]] = []
        for idx, dev in enumerate(devices):
            if dev.get("max_output_channels", 0) > 0:
                output_devices.append({
                    "id": idx,
                    "name": dev.get("name", f"Device {idx}"),
                    "max_output_channels": dev.get("max_output_channels", 0),
                    "default_samplerate": dev.get("default_samplerate", 44100),
                })
        return output_devices

    @property
    def is_playing(self) -> bool:
        """Return True if audio is currently playing."""
        return self._is_playing

    def play(
        self,
        audio: np.ndarray,
        sample_rate: int,
        stop_event: Optional[threading.Event] = None,
    ) -> None:
        """Play a 1D float32 audio array through speakers synchronously.

        Supports interruption via `stop_event` or `stop()`.
        """
        if audio is None or audio.size == 0:
            return

        duration = float(audio.shape[0]) / float(sample_rate)
        audio_f32 = audio.astype(np.float32, copy=False)

        with self._lock:
            self._is_playing = True
            try:
                sd.play(
                    audio_f32,
                    samplerate=sample_rate,
                    device=self.device_id,
                    blocking=False,
                )
                start = time.monotonic()
                while (time.monotonic() - start) < duration:
                    if stop_event is not None and stop_event.is_set():
                        logger.debug("Audio playback interrupted by stop_event.")
                        break
                    if not self._is_playing:
                        break
                    time.sleep(0.05)
                sd.wait() if (self._is_playing and (stop_event is None or not stop_event.is_set())) else None
            except sd.PortAudioError as e:
                logger.error("Audio playback error: %s", e)
                raise AudioOutputError(f"Speaker playback failed: {e}") from e
            except Exception as e:
                logger.error("Unexpected playback error: %s", e)
                raise AudioOutputError(f"Speaker playback failed: {e}") from e
            finally:
                try:
                    sd.stop()
                except Exception:
                    pass
                self._is_playing = False

    def stop(self) -> None:
        """Interrupt active playback immediately."""
        self._is_playing = False
        try:
            sd.stop()
        except Exception:
            pass

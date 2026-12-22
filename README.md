# STARVA - Local Autonomous AI Desktop Voice Agent

STARVA is a free, offline-first autonomous AI desktop assistant for Windows. It uses **Ollama** for local LLM inference, **Faster-Whisper** for local Speech-to-Text, and **Piper TTS** for local Text-to-Speech—requiring zero paid APIs, zero cloud speech services, and zero external API keys.

The application is controlled entirely through the Windows Terminal.

---

## Architecture Overview

### Phase 1: Core AI Brain & Terminal Controller
- **Local Brain (`starva/brain.py`)**: Direct HTTP connection to Ollama's local REST API (`http://localhost:11434`) with streaming support and error/timeout handling.
- **Agent Foundation (`starva/agent.py`)**: Stateful conversational memory, input sanitization (`starva/security.py`), and extensible tool registry hooks.
- **Terminal Controller (`launcher.py` & `starva/cli.py`)**: Process lifecycle management (`start`, `stop`, `status`, `run`, `voice`) with PID tracking and `psutil` cleanup.
- **Configuration & State (`starva/config.py` & `starva/state.py`)**: JSON settings validation, rotating logs (`logs/starva.log`), and state serialization (`data/state.json`).

### Phase 2: Voice Recognition & Speech Synthesis (Half-Duplex Pipeline)
```text
MICROPHONE (sounddevice)
    ↓
AUDIO CAPTURE (starva/voice/audio_input.py)
    ↓
VOICE ACTIVITY / SILENCE DETECTION (starva/voice/vad.py)
    ↓  [mic stream closed before processing/speaking]
FASTER-WHISPER STT (starva/voice/speech_to_text.py)
    ↓
TRANSCRIBED TEXT → EXISTING STARVA AGENT → OLLAMA (qwen2.5:3b)
    ↓
GENERATED RESPONSE
    ↓
PIPER TTS (starva/voice/text_to_speech.py)
    ↓
LAPTOP SPEAKERS (starva/voice/audio_output.py)
    ↓
[mic listening resumes only after playback finishes]
```

Half-duplex operation guarantees STARVA never hears or transcribes its own spoken responses.

---

## Offline Operation vs. One-Time Downloads

- **One-time internet downloads**:
  1. Installing Python packages via `pip install -r requirements.txt`
  2. Pulling the Ollama model (`ollama pull qwen2.5:3b`)
  3. Downloading the Piper voice model (`python -m piper_tts.download_voices ...`)
  4. First-time Faster-Whisper model download from Hugging Face (`tiny`, `base`, or `small`)
- **Runtime execution**: 100% offline. No audio, text, or prompts leave your Windows machine.

---

## Project Structure

```text
Starva/
│
├── config/
│   └── settings.json            # Application & voice configuration
├── data/
│   ├── starva.pid               # Active process PID file
│   └── state.json               # Serialized agent runtime state
├── logs/
│   └── starva.log               # Rotating system logs
├── models/
│   └── piper/                   # Downloaded Piper .onnx & .onnx.json voice models
├── starva/
│   ├── agent.py                 # Conversational agent & history manager
│   ├── app.py                   # Interactive text terminal application
│   ├── brain.py                 # Ollama local HTTP API client
│   ├── cli.py                   # CLI controller commands
│   ├── config.py                # Configuration loader & validator
│   ├── security.py              # Input sanitization & safety guardrails
│   ├── state.py                 # StateManager & rotating logging setup
│   └── voice/
│       ├── __init__.py
│       ├── vad.py               # RMS energy voice activity & silence detection
│       ├── audio_input.py       # Half-duplex microphone capture (sounddevice)
│       ├── speech_to_text.py    # Local Faster-Whisper STT (EN/HI/auto)
│       ├── text_to_speech.py    # Local Piper TTS synthesis
│       ├── audio_output.py      # Interruptible speaker playback (sounddevice)
│       └── voice_controller.py  # Coordinates the half-duplex voice loop
├── tests/
│   ├── test_brain.py            # Phase 1 Brain & Agent unit tests
│   ├── test_cli.py              # Phase 1 Config, State & CLI unit tests
│   ├── test_live_ollama.py      # Live Ollama integration tests
│   └── test_voice.py            # Phase 2 Voice pipeline unit tests
├── launcher.py                  # Terminal controller CLI entrypoint
├── requirements.txt             # Python dependencies
└── README.md                    # Documentation
```

---

## Prerequisites & Installation (Windows 10/11)

1. **Python 3.10+** (verified on **Python 3.13.1** on Windows 11).
2. **Ollama for Windows**: Download from [ollama.com](https://ollama.com), then run:
   ```powershell
   ollama serve
   ollama pull qwen2.5:3b
   ```
3. **Create Virtual Environment & Install Dependencies**:
   ```powershell
   cd "C:\Users\<YourUser>\OneDrive\Desktop\Starva"
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

### Faster-Whisper Setup
`faster-whisper` is installed automatically via `requirements.txt`. On first run, it downloads the configured model (`tiny`, `base`, or `small`) to your local Hugging Face cache. If CUDA runtime libraries (such as `cublas64_12.dll`) are not installed, STARVA automatically falls back to CPU (`int8`) inference.

### Piper TTS & Voice Model Setup
`piper-tts` (`>=1.9.0`) is installed via `requirements.txt`. Download the default English voice model once:
```powershell
python -m piper_tts.download_voices en_US-lessac-medium --download-dir models/piper
```
This downloads `en_US-lessac-medium.onnx` and `en_US-lessac-medium.onnx.json` into `models/piper/`.

To use a Hindi voice later, download a Hindi Piper voice (e.g. `hi_IN-rohan-medium` or `hi_IN-pratham-medium`) and update `voice.piper_model_path` in `config/settings.json`.

### Microphone Setup
To list available Windows audio input devices and find your microphone ID:
```powershell
python -c "from starva.voice import AudioInput; print(AudioInput.list_input_devices())"
```
Set `"mic_device_id": null` in `config/settings.json` to use your Windows default microphone, or set it to the integer device ID.

---

## Usage Commands

### Start Voice Mode
```powershell
python launcher.py voice
```
Optional overrides:
```powershell
python launcher.py voice --model qwen2.5:3b --language en --mic-id 1
```

### Stop Voice Mode
- Speak any of the built-in voice commands:
  - `"STARVA, stop listening."`
  - `"STARVA, shut down."`
  - `"STARVA, exit."`
- Or press `Ctrl+C` in the terminal.

### Text Mode & Background Controller (Phase 1)
```powershell
python launcher.py start     # Start background console window
python launcher.py status    # Check PID, uptime, memory, and Ollama status
python launcher.py stop      # Gracefully stop running STARVA process
python launcher.py run       # Run interactive text mode in current terminal
```

---

## Configuration (`config/settings.json`)

```json
"voice": {
  "enabled": true,
  "stt_engine": "faster-whisper",
  "whisper_model": "base",
  "stt_language": "auto",
  "compute_device": "auto",
  "mic_device_id": null,
  "output_device_id": null,
  "sample_rate": 16000,
  "silence_threshold": 0.015,
  "silence_duration": 1.5,
  "max_recording_duration": 30.0,
  "tts_engine": "piper",
  "piper_model_path": "models/piper/en_US-lessac-medium.onnx",
  "speech_speed": 1.0
}
```

- `stt_language`: `"auto"` (auto-detect English/Hindi), `"en"`, or `"hi"`.
- `whisper_model`: `"tiny"`, `"base"`, or `"small"`.
- `silence_threshold`: Raise (e.g. `0.03`) in noisy rooms; lower (e.g. `0.008`) for quiet microphones.

---

## Running Tests

```powershell
pytest -v
```

All unit tests mock microphone, speaker, Faster-Whisper, Piper, and Ollama HTTP APIs so they run without audio hardware or an active Ollama server. Live Ollama integration tests in `tests/test_live_ollama.py` auto-skip if Ollama is offline.

---

## Troubleshooting

1. **"Piper voice model not found"**:
   Run `python -m piper_tts.download_voices en_US-lessac-medium --download-dir models/piper`.
2. **"Microphone device unavailable"**:
   Check Windows microphone privacy permissions (`Settings > Privacy & security > Microphone`) and verify `mic_device_id` in `config/settings.json`.
3. **STARVA keeps recording in a noisy room**:
   Increase `voice.silence_threshold` (e.g. from `0.015` to `0.035`) in `config/settings.json`.
4. **CUDA DLL error (`cublas64_12.dll is not found`)**:
   STARVA automatically falls back to CPU (`int8`). To skip the CUDA probe, set `"compute_device": "cpu"` in `config/settings.json`.

---

## Known Limitations (Phase 2)

- No wake-word detection (uses continuous half-duplex listening with silence detection).
- No desktop, browser, file, or shell automation yet (reserved for later phases).
- Piper TTS uses English by default; Hindi TTS requires downloading a Hindi Piper `.onnx` model and updating `piper_model_path`.

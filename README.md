# STARVA - Local Autonomous AI Desktop Voice Agent

STARVA is a free, offline-first autonomous AI desktop assistant for Windows 10/11. It combines **Ollama** (`qwen2.5:3b`) for local LLM reasoning and tool calling, **Faster-Whisper** for local Speech-to-Text, **Piper TTS** for local Text-to-Speech, and **controlled Windows desktop & file automation**—all running 100% locally with zero paid APIs.

---

## Architecture Overview

### Phase 1: Core AI Brain & Terminal Controller
- **Local Brain (`starva/brain.py`)**: Direct HTTP connection to Ollama (`/api/chat`, `/api/tags`, `/api/version`) including structured tool calling (`chat_with_tools`).
- **Terminal Controller (`launcher.py` & `starva/cli.py`)**: Lifecycle commands (`start`, `stop`, `status`, `run`, `voice`) with PID tracking and `psutil` cleanup.

### Phase 2: Voice Recognition & Speech Synthesis
- Half-duplex voice pipeline (`starva/voice/`):
  `Microphone (sounddevice) → VAD (vad.py) → Faster-Whisper (speech_to_text.py) → StarvaAgent → Piper TTS (text_to_speech.py) → Speakers (audio_output.py)`.
- Microphone stream always closes before TTS playback so STARVA never hears itself.

### Phase 3: Windows Desktop Control & Local File Management
```text
VOICE / TEXT INPUT
    ↓
EXISTING STARVA AGENT (starva/agent.py)
    ↓
OLLAMA STRUCTURED TOOL SELECTION (qwen2.5:3b)
    ↓
SECURITY & PERMISSION VALIDATION (starva/safety/)
    ├── PermissionLevel (LOW / MODERATE / HIGH / PROHIBITED)
    ├── PathValidator (allowlisted directories, traversal & system-path blocking)
    └── ConfirmationManager (unambiguous, expiring confirmations)
    ↓
DESKTOP / FILE TOOL EXECUTION (starva/tools/)
    ↓
STRUCTURED TOOL RESULT → OLLAMA RESPONSE → USER (Text / Piper TTS)
```

---

## Supported Desktop Operations

1. **Application Control (`starva/tools/application_control.py`, `process_manager.py`)**:
   - Open apps by natural alias: `vscode`, `chrome`, `notepad`, `calculator`, `explorer`, `settings`, `taskmgr`, `powershell`, `cmd`, `spotify`, `android_studio`, `pycharm`.
   - Close validated apps safely (never terminates arbitrary LLM-supplied process names; asks for confirmation before closing apps that may hold unsaved work).
2. **Local File & Folder Management (`starva/tools/file_manager.py`)**:
   - Folders: create, list, open in File Explorer, rename, move, delete (to Recycle Bin via `send2trash`).
   - Files: create text/Python files, read text files, rename, copy, move, open with default app, search by name/extension/largest size.
3. **Keyboard & Mouse Control (`starva/tools/keyboard_control.py`, `mouse_control.py`)**:
   - Type sanitized text (with length limits), press keys (`enter`, `escape`, `tab`, arrows), execute safe shortcuts (`ctrl+c`, `ctrl+v`, `ctrl+a`, `alt+tab`, `win+down`), move/click/scroll within validated screen bounds.
4. **Screenshots (`starva/tools/screenshot.py`)**:
   - Capture screen on explicit user request and save PNGs to `data/screenshots/`.

---

## Security, Permissions & Confirmation Workflow

### Four Permission Levels (`starva/safety/permissions.py`)
- **LEVEL 1 — LOW RISK** (runs immediately): open application, open folder, take screenshot, list directory, read ordinary text file, search files.
- **LEVEL 2 — MODERATE RISK**: create folder/file, rename, move, copy, type text, keyboard shortcuts, mouse clicks. Requires confirmation if overwriting/replacing existing data.
- **LEVEL 3 — HIGH RISK** (always requires confirmation): delete file/folder (sent to Windows Recycle Bin via `send2trash`), force-close or close apps with unsaved work, overwrite existing files.
- **LEVEL 4 — PROHIBITED** (always blocked): arbitrary shell/PowerShell execution, credential extraction, disabling antivirus/firewall, modifying Windows system files or HKLM registry, hidden surveillance.

### Allowed File Paths (`starva/safety/path_validator.py`)
By default, file operations are strictly restricted to:
- **Desktop**
- **Documents**
- **Downloads**
- **STARVA project directory**

Path traversal (`..`), Windows system folders (`C:\Windows`, `Program Files`, `System32`), and credential folders (`.ssh`, `.aws`, Windows Credentials) are always rejected.

### Confirmation Workflow (`starva/safety/confirmation_manager.py`)
High-risk actions require an unambiguous confirmation matching the target (e.g., `"Yes, delete report.txt"`). A bare `"yes"` does not authorize a pending deletion, and confirmations expire after `confirmation_timeout` seconds (default: `30`).

---

## Installation (Windows 10/11)

1. **Ollama Setup**:
   ```powershell
   ollama serve
   ollama pull qwen2.5:3b
   ```
2. **Python Environment**:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. **Piper English Voice Model (one-time download)**:
   ```powershell
   python -m piper_tts.download_voices en_US-lessac-medium --download-dir models/piper
   ```

---

## Usage Commands

```powershell
python launcher.py voice    # Offline voice mode (Mic -> STT -> Agent/Tools -> TTS)
python launcher.py run      # Interactive text mode in current terminal
python launcher.py start    # Start background console window
python launcher.py status   # Diagnostics (PID, uptime, memory, Ollama status)
python launcher.py stop     # Gracefully stop background STARVA process
```

### Example Voice / Text Commands
- `"STARVA, open Visual Studio Code."`
- `"STARVA, create a folder called AI Projects on my Desktop."`
- `"STARVA, create a file called hello.py inside Desktop/AI Projects."`
- `"STARVA, find the largest files in my Downloads folder."`
- `"STARVA, take a screenshot."`
- `"STARVA, close Notepad."`
- `"STARVA, stop listening."`

---

## Configuration (`config/settings.json`)

Desktop settings under `"desktop"`:
- `enabled`: Enable/disable desktop & file tools (`true`).
- `screenshot_dir`: Output folder for screenshots (`"data/screenshots"`).
- `confirmation_timeout`: Seconds before pending confirmations expire (`30`).
- `allowed_directories`: Optional custom allowlist (empty = Desktop, Documents, Downloads, STARVA).
- `custom_application_paths`: Map of `app_id -> full_exe_path` for custom install locations.
- `application_aliases`: Map of `app_id -> list of spoken aliases`.

---

## Running Tests

```powershell
pytest -v
```

All unit tests mock desktop GUI, audio hardware, STT/TTS models, and Ollama HTTP calls. Live Ollama tests in `tests/test_live_ollama.py` auto-skip if Ollama is offline.

---

## Known Limitations & Troubleshooting

- **What STARVA cannot control**: Arbitrary shell commands, Windows system/credential folders, antivirus/firewall settings, browser DOM interaction, or wake-word activation (reserved for later phases).
- **App not found**: Add the full `.exe` path under `desktop.custom_application_paths` in `config/settings.json`.
- **CUDA DLL missing**: Faster-Whisper falls back automatically to CPU (`int8`) if `cublas64_12.dll` is not installed.
- **Locked desktop / UAC prompts**: `pyautogui` cannot interact with elevated UAC dialogs or a locked Windows session.

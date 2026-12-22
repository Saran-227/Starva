# STARVA - Local Autonomous AI Desktop Voice Agent

STARVA is a free, offline-first autonomous AI desktop assistant for Windows 10/11. It combines **Ollama** (`qwen2.5:3b`) for local LLM reasoning and tool calling, **Faster-Whisper** for local Speech-to-Text, **Piper TTS** for local Text-to-Speech, **PyAutoGUI** for desktop automation, and **Playwright + Controlled Coding/Execution** for autonomous browser, web research, and coding workflows.

---

## Architecture Overview

- **Phase 1 — Core AI Brain & Terminal Controller**: `starva/brain.py`, `starva/cli.py`, `launcher.py`, `starva/config.py`, `starva/state.py`
- **Phase 2 — Voice Recognition & Speech Synthesis**: Half-duplex `Microphone → VAD → Faster-Whisper → StarvaAgent → Piper TTS → Speakers` (`starva/voice/`)
- **Phase 3 — Windows Desktop Control & Local File Management**: App control, mouse/keyboard, screenshots, and allowlisted file management (`starva/tools/`)
- **Phase 4 — Autonomous Coding & Browser Agent**:
  - **Browser Automation (`starva/browser/`)**: Playwright Chromium session manager, SSRF/redirect guards (`URLValidator`), untrusted-content sanitization (`PageExtractor`), and consequential-click/form confirmation.
  - **Web Research (`starva/research/`)**: Free DuckDuckGo HTML search via `httpx` + `BeautifulSoup` (requires internet; no API key required).
  - **Autonomous Coding (`starva/coding/`)**: Workspace-restricted code reader/editor (`WorkspaceManager` with symlink-escape blocking), atomic file writes (`os.replace`), timestamped pre-edit backups (`BackupManager`), and change tracking.
  - **Controlled Command Execution (`starva/execution/`)**: `shell=False` allowlisted runner (`pytest`, workspace Python scripts, `npm test`/`run build`, configured C++ compiler, read-only `git`) with per-argument validation, timeouts, and process-tree cleanup.
  - **Task Planner (`starva/planning/`)**: Bounded sequential planner (`max_steps`, `max_iterations`, `step_timeout`) preventing infinite tool loops.

---

## Security Architecture

- **SSRF & Network Guard (`starva/safety/url_validator.py`)**: Blocks `file://`, `localhost`, loopback, link-local, and private-network IPs on initial URLs and every redirect hop.
- **Untrusted Web Data (`starva/safety/untrusted_content.py`)**: Wraps all extracted webpage/search text in `[UNTRUSTED_WEB_DATA]` delimiters and filters prompt-injection attempts.
- **Workspace & Symlink Isolation (`starva/coding/workspace_manager.py`)**: Coding edits are restricted strictly to `coding.authorized_workspaces` (defaulting only to the STARVA project root—never Desktop/Documents/Downloads automatically).
- **Bound, Single-Use Confirmations (`starva/safety/confirmation_manager.py`)**: High-risk actions (file deletion, overwrites, form submissions, consequential browser clicks, running project scripts/tests/builds) are bound to an exact SHA-256 `action_signature`, expire after `confirmation_timeout`, cannot be replayed, and cannot be authorized by webpage or LLM output.

---

## Installation (Windows 10/11)

```powershell
# 1. Ollama
ollama serve
ollama pull qwen2.5:3b

# 2. Python environment & dependencies
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium

# 3. Piper English voice model (one-time download)
python -m piper_tts.download_voices en_US-lessac-medium --download-dir models/piper
```

---

## Usage Commands

```powershell
python launcher.py voice    # Voice mode (Mic -> STT -> Agent/Tools -> TTS)
python launcher.py run      # Interactive text mode
python launcher.py start    # Background console window
python launcher.py status   # Status diagnostics
python launcher.py stop     # Graceful shutdown
```

### Example Phase 4 Voice / Text Commands
- `"STARVA, open https://docs.python.org in the browser."`
- `"STARVA, search the web for Python 3.13 release notes."`
- `"STARVA, inspect my STARVA project workspace."`
- `"STARVA, read starva/brain.py."`
- `"STARVA, run the tests in this project."`

---

## Running Tests

```powershell
pytest -v
```

All unit tests mock browser, HTTP, desktop GUI, and audio hardware so they run safely without modifying user files. Live Ollama tests auto-skip when Ollama is offline.

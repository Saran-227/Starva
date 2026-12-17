# STARVA - Local Autonomous AI Desktop Voice Agent

STARVA is an intelligent, completely free, and locally running AI assistant for Windows. It operates 100% offline using **Ollama** as its local inference engine—requiring zero external API keys, zero paid subscriptions, and ensuring full user privacy.

The application is controlled and monitored entirely through the Windows Terminal.

---

## Architecture & Phase 1 Scope

In **Phase 1: Core AI Brain & Terminal Controller**, STARVA implements the foundation of the agent:

- **Local Brain (`starva/brain.py`)**: Direct HTTP connection to Ollama's local REST API (`http://localhost:11434`), streaming token generator, model verification, and comprehensive connection error/timeout handling.
- **Agent Foundation (`starva/agent.py`)**: Stateful conversational memory management, system instruction handling, input sanitization, and structured tool registration hooks ready for future phases.
- **Process & Terminal Controller (`launcher.py` & `starva/cli.py`)**: Process lifecycle management (`start`, `stop`, `status`, `run`) with PID tracking, stale PID recovery, duplicate prevention, and graceful shutdown via `psutil`.
- **Configuration (`starva/config.py`)**: JSON-based settings management with dataclass validation and fallback defaults.
- **Logging & State (`starva/state.py`)**: Rotating log handlers (`logs/starva.log`) and runtime state serialization (`data/state.json`).

> **Note**: Phase 1 focuses exclusively on the core AI brain and terminal controller. Voice input (STT), speech output (TTS), desktop automation, and browser tools are designed for future phases.

---

## Project Structure

```text
Starva/
│
├── config/
│   └── settings.json            # Application configuration
│
├── data/
│   ├── .gitkeep
│   ├── starva.pid               # Active process PID file
│   └── state.json               # Serialized agent runtime state
│
├── logs/
│   ├── .gitkeep
│   └── starva.log               # Rotating system and conversation logs
│
├── starva/
│   ├── __init__.py              # Package entrypoint & version
│   ├── agent.py                 # Conversational agent & history manager
│   ├── app.py                   # Main interactive terminal application
│   ├── brain.py                 # Ollama HTTP API brain client
│   ├── cli.py                   # CLI controller commands implementation
│   ├── config.py                # Configuration loader & validator
│   ├── security.py             # Input sanitization and safety guardrails
│   ├── state.py                 # StateManager & rotating logging setup
│   ├── tools/                   # Tool registry stubs (Phase 2+)
│   └── voice/                   # Voice processing stubs (Phase 3+)
│
├── tests/
│   ├── __init__.py
│   ├── test_brain.py            # Unit tests for Brain, Agent, and Security
│   ├── test_cli.py              # Unit tests for Config, State, and CLI
│   └── test_live_ollama.py      # Live integration tests with Ollama
│
├── launcher.py                  # Terminal controller CLI entrypoint
├── requirements.txt             # Project dependencies
├── .gitignore                   # Git ignore rules
└── README.md                    # Documentation
```

---

## Prerequisites

1. **Windows 10 / 11**
2. **Python 3.10+** (Python 3.13 recommended)
3. **Ollama for Windows**

### Ollama Setup

1. Download and install Ollama from [ollama.com](https://ollama.com).
2. Start the Ollama local daemon:
   ```powershell
   ollama serve
   ```
3. Pull the default STARVA model (`qwen2.5:3b`):
   ```powershell
   ollama pull qwen2.5:3b
   ```
4. Verify installed models:
   ```powershell
   ollama list
   ```

---

## Installation

1. Clone or open the STARVA project directory:
   ```powershell
   cd "C:\Users\<YourUser>\OneDrive\Desktop\Starva"
   ```

2. Create and activate a Python virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

3. Install required dependencies:
   ```powershell
   pip install -r requirements.txt
   ```

---

## Usage

STARVA is managed through `launcher.py`.

### 1. Start STARVA

To start STARVA as a background process and open an interactive console window:
```powershell
python launcher.py start
```

Optional flags:
- `--detached`: Run purely in the background without opening a new console window.
- `--model <name>`: Override the model specified in `settings.json` (e.g. `python launcher.py start --model llama3.2:1b`).

### 2. Check Status

To inspect process PID, uptime, memory, CPU, Ollama health, and active model:
```powershell
python launcher.py status
```

Example output:
```text
============================================================
                    STARVA STATUS REPORT                    
============================================================
  Agent Status:      RUNNING
  Process PID:       20412
  Uptime:            0:04:12
  Memory (RSS):      28.4 MB
  CPU Usage:         0.0 %
  Ollama Server:     ONLINE (http://localhost:11434)
  Configured Model:  qwen2.5:3b (AVAILABLE)
  Log File:          logs/starva.log
  State File:        data/state.json
============================================================
```

### 3. Stop STARVA

To gracefully terminate the running process and clean up PID and state files:
```powershell
python launcher.py stop
```

### 4. Interactive Foreground Mode

To run STARVA directly in your current terminal session:
```powershell
python launcher.py run
```
or:
```powershell
python -m starva.app
```

Within the interactive chat session, the following built-in commands are supported:
- `help` or `/help`: Display available in-session commands.
- `status` or `/status`: Show live session uptime, memory, and model information.
- `clear` or `/clear`: Reset conversation history.
- `history` or `/history`: View previous dialogue turns in the current session.
- `exit` or `quit`: Gracefully terminate STARVA.

---

## Configuration

Settings are stored in `config/settings.json`:

```json
{
  "ollama": {
    "base_url": "http://localhost:11434",
    "model": "qwen2.5:3b",
    "request_timeout": 60,
    "connect_timeout": 5
  },
  "agent": {
    "name": "STARVA",
    "system_prompt": "You are STARVA, an intelligent, helpful, and concise local AI desktop assistant running completely offline on Windows. Answer questions clearly and assist the user with their tasks.",
    "max_history_turns": 20
  },
  "logging": {
    "level": "INFO",
    "log_file": "logs/starva.log",
    "max_bytes": 10485760,
    "backup_count": 5
  },
  "process": {
    "pid_file": "data/starva.pid",
    "state_file": "data/state.json"
  }
}
```

---

## Running Tests

The test suite includes full unit tests (with mocked HTTP and process APIs) and live Ollama tests (auto-skipped if Ollama is offline):

```powershell
pytest -v
```

All unit tests run completely offline without requiring Ollama to be running.

---

## Troubleshooting

1. **Error: "Ollama is not running at http://localhost:11434"**
   - Ensure the Ollama service is active. Run `ollama serve` in a terminal or verify the Ollama tray icon is running in the Windows taskbar.

2. **Warning: "Model 'qwen2.5:3b' is not installed in Ollama"**
   - Download the model using:
     ```powershell
     ollama pull qwen2.5:3b
     ```

3. **Stale PID / Multiple Instances**
   - If STARVA was closed unexpectedly, `launcher.py start` and `launcher.py status` automatically detect dead PIDs, clean up stale files, and allow fresh startups. You can also run:
     ```powershell
     python launcher.py stop
     ```

4. **PowerShell Script Execution Policy Error**
   - If `.venv\Scripts\Activate.ps1` is blocked by PowerShell execution policies, run:
     ```powershell
     Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
     ```


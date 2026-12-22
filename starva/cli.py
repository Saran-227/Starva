"""Terminal controller and CLI command processor for STARVA."""

from __future__ import annotations

import argparse
import datetime
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

import psutil

try:
    import colorama
    from colorama import Fore, Style
    colorama.init(autoreset=True)
except ImportError:
    class _EmptyStyle:
        def __getattr__(self, name: str) -> str:
            return ""
    Fore = _EmptyStyle()
    Style = _EmptyStyle()

from starva.brain import OllamaBrain
from starva.config import AppConfig, ConfigError, load_config
from starva.state import AgentStatus, StateManager


def start_starva(
    config: AppConfig,
    detached: bool = False,
    override_model: Optional[str] = None,
) -> int:
    """Start STARVA as a background or new-console process.
    
    Returns exit code (0 for success, 1 for error).
    """
    state_mgr = StateManager(
        state_file=config.process.state_file,
        pid_file=config.process.pid_file,
    )
    existing_pid = state_mgr.read_pid()

    if existing_pid is not None:
        if state_mgr.is_process_running(existing_pid):
            print(f"{Fore.YELLOW}[WARN] STARVA is already running with PID {existing_pid}.{Style.RESET_ALL}")
            print(f"Run 'python launcher.py status' or 'python launcher.py stop'.")
            return 1
        else:
            print(f"{Fore.YELLOW}[INFO] Found stale PID {existing_pid}. Cleaning up stale files...{Style.RESET_ALL}")
            state_mgr.cleanup()

    # Pre-check Ollama brain
    target_model = override_model or config.ollama.model
    brain = OllamaBrain(
        base_url=config.ollama.base_url,
        model=target_model,
        request_timeout=config.ollama.request_timeout,
        connect_timeout=config.ollama.connect_timeout,
    )

    if not brain.is_running():
        print(f"{Fore.RED}[ERROR] Ollama is not running at {config.ollama.base_url}.{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}Please start Ollama before launching STARVA ('ollama serve').{Style.RESET_ALL}")
        return 1

    if not brain.model_exists(target_model):
        print(f"{Fore.YELLOW}[WARN] Model '{target_model}' is not found in Ollama.{Style.RESET_ALL}")
        print(f"Run 'ollama pull {target_model}' or configure an installed model.")

    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join(sys.path)
    executable = getattr(sys, "_base_executable", sys.executable)
    cmd = [executable, "-m", "starva.app"]

    creationflags = 0
    if sys.platform == "win32":
        if detached:
            creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            creationflags = subprocess.CREATE_NEW_CONSOLE

    try:
        proc = subprocess.Popen(
            cmd,
            env=env,
            creationflags=creationflags,
            cwd=str(Path(__file__).resolve().parent.parent),
        )
    except Exception as e:
        print(f"{Fore.RED}[ERROR] Failed to spawn STARVA process: {e}{Style.RESET_ALL}")
        return 1

    pid = proc.pid
    state_mgr.write_pid(pid)
    state_mgr.save_state(
        status=AgentStatus.RUNNING,
        pid=pid,
        model=target_model,
        details={"started_via": "launcher", "mode": "detached" if detached else "console"},
    )

    # Allow process a moment to verify it hasn't crashed on startup
    time.sleep(0.5)
    if proc.poll() is not None:
        print(f"{Fore.RED}[ERROR] STARVA process terminated unexpectedly with exit code {proc.returncode}.{Style.RESET_ALL}")
        print(f"Check log file at '{config.logging.log_file}' for details.")
        state_mgr.cleanup()
        return 1

    print(f"{Fore.GREEN}[SUCCESS] STARVA started successfully.{Style.RESET_ALL}")
    print(f"  PID:    {pid}")
    print(f"  Model:  {target_model}")
    print(f"  Status: RUNNING")
    if not detached and sys.platform == "win32":
        print(f"  A separate Windows Terminal / Console window has been opened for interaction.")
    print(f"  Use 'python launcher.py status' to monitor or 'python launcher.py stop' to terminate.")
    return 0


def stop_starva(config: AppConfig, timeout: int = 5) -> int:
    """Stop running STARVA process gracefully.
    
    Returns exit code (0 for success, 1 for error).
    """
    state_mgr = StateManager(
        state_file=config.process.state_file,
        pid_file=config.process.pid_file,
    )
    pid = state_mgr.read_pid()

    if pid is None:
        print(f"{Fore.YELLOW}[INFO] STARVA is not running (no PID file found).{Style.RESET_ALL}")
        state_mgr.cleanup()
        return 0

    if not psutil.pid_exists(pid):
        print(f"{Fore.YELLOW}[INFO] Found stale PID file for non-existent process {pid}. Cleaned up.{Style.RESET_ALL}")
        state_mgr.cleanup()
        return 0

    try:
        proc = psutil.Process(pid)
    except psutil.NoSuchProcess:
        print(f"{Fore.YELLOW}[INFO] Process {pid} no longer exists. Cleaned up.{Style.RESET_ALL}")
        state_mgr.cleanup()
        return 0

    print(f"Stopping STARVA process (PID: {pid})...")
    try:
        proc.terminate()
        try:
            proc.wait(timeout=timeout)
        except psutil.TimeoutExpired:
            print(f"{Fore.YELLOW}Process did not terminate within {timeout}s, killing forcibly...{Style.RESET_ALL}")
            proc.kill()
            proc.wait(timeout=3)
    except (psutil.NoSuchProcess, psutil.AccessDenied) as e:
        print(f"{Fore.YELLOW}Notice during termination: {e}{Style.RESET_ALL}")

    state_mgr.cleanup()
    print(f"{Fore.GREEN}[SUCCESS] STARVA (PID: {pid}) stopped cleanly.{Style.RESET_ALL}")
    return 0


def get_status(config: AppConfig) -> int:
    """Check and display comprehensive status of STARVA."""
    state_mgr = StateManager(
        state_file=config.process.state_file,
        pid_file=config.process.pid_file,
    )
    pid = state_mgr.read_pid()
    state_data = state_mgr.load_state()

    is_running = False
    proc_info = {}

    if pid is not None:
        if state_mgr.is_process_running(pid):
            is_running = True
            try:
                proc = psutil.Process(pid)
                mem = proc.memory_info().rss / (1024 * 1024)
                cpu = proc.cpu_percent(interval=0.1)
                create_time = datetime.datetime.fromtimestamp(proc.create_time())
                uptime = datetime.datetime.now() - create_time
                uptime_str = str(uptime).split(".")[0]
                proc_info = {
                    "memory_mb": f"{mem:.1f} MB",
                    "cpu_percent": f"{cpu:.1f} %",
                    "uptime": uptime_str,
                }
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                is_running = False

        if not is_running:
            # Stale PID cleanup
            state_mgr.cleanup()
            pid = None

    brain = OllamaBrain(
        base_url=config.ollama.base_url,
        model=config.ollama.model,
        request_timeout=config.ollama.request_timeout,
        connect_timeout=config.ollama.connect_timeout,
    )
    ollama_online = brain.is_running()
    model_installed = brain.model_exists() if ollama_online else False

    status_color = Fore.GREEN if is_running else Fore.RED
    status_label = "RUNNING" if is_running else "STOPPED"

    print("=" * 60)
    print("                    STARVA STATUS REPORT                    ")
    print("=" * 60)
    print(f"  Agent Status:      {status_color}{status_label}{Style.RESET_ALL}")
    print(f"  Process PID:       {pid if pid else 'None'}")
    if is_running and proc_info:
        print(f"  Uptime:            {proc_info.get('uptime')}")
        print(f"  Memory (RSS):      {proc_info.get('memory_mb')}")
        print(f"  CPU Usage:         {proc_info.get('cpu_percent')}")
    print(f"  Ollama Server:     {Fore.GREEN if ollama_online else Fore.RED}{'ONLINE' if ollama_online else 'OFFLINE'}{Style.RESET_ALL} ({config.ollama.base_url})")
    print(f"  Configured Model:  {config.ollama.model} ({'AVAILABLE' if model_installed else 'MISSING / UNREACHABLE'})")
    print(f"  Log File:          {config.logging.log_file}")
    print(f"  State File:        {config.process.state_file}")
    print("=" * 60)

    return 0


def run_interactive_foreground(config: AppConfig) -> int:
    """Run STARVA directly in the current terminal window."""
    from starva.app import StarvaApp
    app = StarvaApp()
    app.run_interactive()
    return 0


def run_voice_mode(
    config: AppConfig,
    override_model: Optional[str] = None,
    override_language: Optional[str] = None,
    override_mic_id: Optional[int] = None,
) -> int:
    """Run STARVA in interactive half-duplex voice mode."""
    from starva.voice.voice_controller import VoiceController

    if override_model:
        config.ollama.model = override_model
    if override_language:
        config.voice.stt_language = override_language
    if override_mic_id is not None:
        config.voice.mic_device_id = override_mic_id

    controller = VoiceController(config=config)
    return controller.run()


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="launcher.py",
        description="STARVA Controller: Start, stop and monitor the local AI voice agent.",
    )
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # start command
    start_parser = subparsers.add_parser("start", help="Start STARVA as a background process")
    start_parser.add_argument(
        "--detached",
        action="store_true",
        help="Run without opening a new console window (headless background)",
    )
    start_parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override the model to use",
    )

    # stop command
    subparsers.add_parser("stop", help="Stop the running STARVA process gracefully")

    # status command
    subparsers.add_parser("status", help="Display current status and resource usage")

    # run command (foreground direct execution)
    subparsers.add_parser("run", help="Run STARVA directly in the current terminal")

    # voice command (Phase 2: interactive voice mode)
    voice_parser = subparsers.add_parser("voice", help="Run STARVA in offline voice mode")
    voice_parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override the Ollama LLM model to use",
    )
    voice_parser.add_argument(
        "--language",
        type=str,
        default=None,
        help="Override STT language (e.g. auto, en, hi)",
    )
    voice_parser.add_argument(
        "--mic-id",
        type=int,
        default=None,
        help="Override microphone device ID",
    )

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """CLI entry point."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if not args.command:
        parser.print_help()
        return 0

    try:
        config = load_config()
    except ConfigError as e:
        print(f"{Fore.RED}[CONFIG ERROR] {e}{Style.RESET_ALL}")
        return 1

    if args.command == "start":
        return start_starva(
            config,
            detached=getattr(args, "detached", False),
            override_model=getattr(args, "model", None),
        )
    elif args.command == "stop":
        return stop_starva(config)
    elif args.command == "status":
        return get_status(config)
    elif args.command == "run":
        return run_interactive_foreground(config)
    elif args.command == "voice":
        return run_voice_mode(
            config,
            override_model=getattr(args, "model", None),
            override_language=getattr(args, "language", None),
            override_mic_id=getattr(args, "mic_id", None),
        )
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())

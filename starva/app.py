"""Main interactive terminal application for STARVA."""

from __future__ import annotations

import logging
import os
import signal
import sys
import time
from pathlib import Path
from typing import Optional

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

from starva.agent import StarvaAgent
from starva.brain import BrainError, OllamaBrain
from starva.config import AppConfig, ConfigError, load_config
from starva.state import AgentStatus, StateManager, setup_logging

logger = logging.getLogger("starva.app")

BANNER = r"""
========================================================================
  ____ _____  _    ______     ___    
 / ___|_   _|/ \  |  _ \ \   / / \   
 \___ \ | | / _ \ | |_) \ \ / / _ \  
  ___) || |/ ___ \|  _ < \ V / ___ \ 
 |____/ |_/_/   \_\_| \_\ \_/ /   \_\
                                      
  STARVA - Local Autonomous AI Desktop Voice Agent (Phase 1)
========================================================================
"""


class StarvaApp:
    """Encapsulates the terminal-based interactive agent runtime."""

    def __init__(self, config_path: Optional[str | Path] = None) -> None:
        self.config: AppConfig = load_config(config_path)
        self.state_manager = StateManager(
            state_file=self.config.process.state_file,
            pid_file=self.config.process.pid_file,
        )
        self.brain = OllamaBrain(
            base_url=self.config.ollama.base_url,
            model=self.config.ollama.model,
            request_timeout=self.config.ollama.request_timeout,
            connect_timeout=self.config.ollama.connect_timeout,
        )
        self.agent = StarvaAgent(
            brain=self.brain,
            system_prompt=self.config.agent.system_prompt,
            max_history_turns=self.config.agent.max_history_turns,
            name=self.config.agent.name,
            desktop_config=self.config.desktop,
            browser_config=self.config.browser,
            research_config=self.config.research,
            coding_config=self.config.coding,
            execution_config=self.config.execution,
            planner_config=self.config.planner,
        )
        self.pid = os.getpid()
        self.start_time = time.time()
        self._running = False

    def setup(self) -> bool:
        """Initialize logging, persist PID, and verify Ollama connectivity."""
        setup_logging(
            log_file=self.config.logging.log_file,
            level=self.config.logging.level,
            max_bytes=self.config.logging.max_bytes,
            backup_count=self.config.logging.backup_count,
            console=False,
        )
        logger.info("STARVA initializing. PID: %d, Model: %s", self.pid, self.config.ollama.model)

        self.state_manager.write_pid(self.pid)
        self.state_manager.save_state(
            status=AgentStatus.STARTING,
            pid=self.pid,
            model=self.config.ollama.model,
            details={"start_time": time.strftime("%Y-%m-%d %H:%M:%S")},
        )

        # Register termination signal handlers
        signal.signal(signal.SIGINT, self._handle_signal)
        signal.signal(signal.SIGTERM, self._handle_signal)

        # Check Ollama readiness
        is_ready, message = self.brain.verify_readiness()
        if not is_ready:
            logger.error("Readiness check failed: %s", message)
            self.state_manager.save_state(
                status=AgentStatus.ERROR,
                pid=self.pid,
                model=self.config.ollama.model,
                details={"error": message},
            )
            print(f"{Fore.RED}[ERROR] {message}{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}Tip: Ensure Ollama is running ('ollama serve') and model is pulled ('ollama pull {self.config.ollama.model}').{Style.RESET_ALL}")
            return False

        logger.info("Readiness verified: %s", message)
        self.state_manager.save_state(
            status=AgentStatus.RUNNING,
            pid=self.pid,
            model=self.config.ollama.model,
            details={"start_time": time.strftime("%Y-%m-%d %H:%M:%S"), "message": message},
        )
        self._running = True
        return True

    def _handle_signal(self, signum: int, frame: Any) -> None:
        """Handle interrupt and termination signals gracefully."""
        sig_name = signal.Signals(signum).name if hasattr(signal, "Signals") else str(signum)
        logger.info("Received termination signal %s. Shutting down gracefully.", sig_name)
        self._running = False
        print(f"\n{Fore.YELLOW}Received shutdown signal. Stopping STARVA...{Style.RESET_ALL}")
        self.shutdown()
        sys.exit(0)

    def print_banner(self) -> None:
        """Display the welcome banner and connection info."""
        print(f"{Fore.CYAN}{BANNER}{Style.RESET_ALL}")
        print(f"  {Fore.GREEN}● Agent Status:{Style.RESET_ALL}   RUNNING (PID: {self.pid})")
        print(f"  {Fore.GREEN}● Model:{Style.RESET_ALL}          {self.config.ollama.model}")
        print(f"  {Fore.GREEN}● Ollama Host:{Style.RESET_ALL}    {self.config.ollama.base_url}")
        print(f"  {Fore.GREEN}● Commands:{Style.RESET_ALL}       Type 'help' for options, 'exit' or Ctrl+C to quit.")
        print("-" * 72 + "\n")

    def handle_builtin_command(self, cmd: str) -> bool:
        """Handle built-in slash or keyword commands.
        
        Returns True if command was handled, False if input should be forwarded to AI.
        """
        norm = cmd.strip().lower()
        if norm in ("exit", "quit", ":q"):
            print(f"{Fore.CYAN}Goodbye! Stopping STARVA...{Style.RESET_ALL}")
            self._running = False
            return True

        if norm in ("help", "/help", "?"):
            print(f"\n{Fore.YELLOW}Available Commands:{Style.RESET_ALL}")
            print("  help, /help      - Show this help message")
            print("  status, /status  - Show brain status, memory and uptime")
            print("  clear, /clear    - Clear conversation memory history")
            print("  history, /history- View conversation history in this session")
            print("  exit, quit       - Gracefully exit the assistant\n")
            return True

        if norm in ("clear", "/clear"):
            self.agent.reset_history()
            print(f"{Fore.GREEN}Conversation history cleared.{Style.RESET_ALL}\n")
            return True

        if norm in ("history", "/history"):
            history = self.agent.get_history()
            if not history:
                print(f"{Fore.YELLOW}No conversation history yet.{Style.RESET_ALL}\n")
                return True
            print(f"\n{Fore.CYAN}--- Conversation History ({len(history)} messages) ---{Style.RESET_ALL}")
            for msg in history:
                role = msg.get("role", "unknown").upper()
                content = msg.get("content", "")
                color = Fore.BLUE if role == "USER" else Fore.GREEN
                print(f"{color}[{role}]{Style.RESET_ALL} {content}")
            print("-" * 50 + "\n")
            return True

        if norm in ("status", "/status"):
            uptime_seconds = int(time.time() - self.start_time)
            mins, secs = divmod(uptime_seconds, 60)
            hours, mins = divmod(mins, 60)
            uptime_str = f"{hours:02d}:{mins:02d}:{secs:02d}"
            is_alive = self.brain.is_running()
            model_ok = self.brain.model_exists()

            print(f"\n{Fore.CYAN}--- STARVA Status Report ---{Style.RESET_ALL}")
            print(f"  PID:              {self.pid}")
            print(f"  Uptime:           {uptime_str}")
            print(f"  Ollama Server:    {'ONLINE' if is_alive else 'OFFLINE'} ({self.brain.base_url})")
            print(f"  Active Model:     {self.brain.model} ({'INSTALLED' if model_ok else 'MISSING'})")
            print(f"  Turns Completed:  {self.agent.turn_count}")
            print(f"  Log File:         {self.config.logging.log_file}")
            print("-" * 35 + "\n")
            return True

        return False

    def run_interactive(self) -> None:
        """Run the main interactive conversation loop in the terminal."""
        if not self.setup():
            self.shutdown()
            sys.exit(1)

        self.print_banner()

        try:
            while self._running:
                try:
                    user_input = input(f"{Fore.CYAN}STARVA > {Style.RESET_ALL}").strip()
                except EOFError:
                    if not sys.stdin or not hasattr(sys.stdin, "isatty") or not sys.stdin.isatty():
                        # Running in headless/detached mode without attached console input
                        time.sleep(0.5)
                        continue
                    break

                if not user_input:
                    continue

                if self.handle_builtin_command(user_input):
                    if not self._running:
                        break
                    continue

                # Forward instruction to AI brain
                print(f"{Fore.GREEN}STARVA: {Style.RESET_ALL}", end="", flush=True)
                try:
                    stream_gen = self.agent.ask(user_input, stream=True)
                    for chunk in stream_gen:
                        print(chunk, end="", flush=True)
                    print("\n")
                except BrainError as e:
                    print(f"\n{Fore.RED}[AI Error] {e}{Style.RESET_ALL}\n")
                except Exception as e:
                    logger.exception("Unexpected error in chat loop: %s", e)
                    print(f"\n{Fore.RED}[Unexpected Error] {e}{Style.RESET_ALL}\n")

        except KeyboardInterrupt:
            print(f"\n{Fore.YELLOW}Interrupted by user.{Style.RESET_ALL}")
        finally:
            self.shutdown()

    def shutdown(self) -> None:
        """Clean up process state, close browser if open, remove PID file, and log shutdown."""
        logger.info("STARVA shutting down. PID: %d", self.pid)
        if hasattr(self.agent, "close"):
            self.agent.close()
        self.state_manager.cleanup()
        print(f"{Fore.GREEN}STARVA stopped cleanly.{Style.RESET_ALL}")


def main() -> None:
    """Entry point for running the STARVA application."""
    try:
        app = StarvaApp()
        app.run_interactive()
    except Exception as e:
        logger.exception("Fatal error in STARVA main: %s", e)
        sys.exit(1)


if __name__ == "__main__":
    main()

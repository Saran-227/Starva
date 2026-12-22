"""Strict command allowlist and per-command argument structure validation."""

from __future__ import annotations

import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from starva.coding.workspace_manager import WorkspaceManager
from starva.safety.path_validator import PathValidationError


class CommandValidationError(Exception):
    """Raised when an executable or argument structure is not permitted."""
    pass


SAFE_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_.\-/:\\]+$")


@dataclass
class CommandSpec:
    """Validated executable + argument list + risk classification."""
    executable: str
    args: List[str]
    requires_confirmation: bool
    description: str


class CommandRegistry:
    """Validates allowlisted commands and individual argument structures."""

    def __init__(
        self,
        workspace_manager: WorkspaceManager,
        cpp_compiler: str = "",
    ) -> None:
        self.workspace_manager = workspace_manager
        self.cpp_compiler = (cpp_compiler or "").strip()

    @staticmethod
    def _validate_token(token: str) -> str:
        t = (token or "").strip()
        if not t or not SAFE_IDENTIFIER_RE.match(t):
            raise CommandValidationError(f"Disallowed argument token: '{token}'")
        return t

    def build_pytest_command(self, target: str = ".", workspace: str = ".") -> CommandSpec:
        """Validate a pytest run inside an authorized workspace."""
        ws = self.workspace_manager.validate_workspace_path(workspace)
        tgt_path = self.workspace_manager.validate_workspace_path(target, base_workspace=ws)
        rel = str(tgt_path.relative_to(ws)) if tgt_path != ws else "."
        return CommandSpec(
            executable=sys.executable,
            args=["-m", "pytest", rel, "-q"],
            requires_confirmation=True,
            description=f"Run pytest on '{rel}' in '{ws.name}'",
        )

    def build_python_script_command(self, script_path: str, workspace: str = ".") -> CommandSpec:
        """Validate running a Python script inside an authorized workspace."""
        ws = self.workspace_manager.validate_workspace_path(workspace)
        script = self.workspace_manager.validate_workspace_path(script_path, base_workspace=ws)
        if script.suffix.lower() != ".py" or not script.is_file():
            raise CommandValidationError(f"Python script not found or invalid: '{script_path}'")
        rel = str(script.relative_to(ws))
        return CommandSpec(
            executable=sys.executable,
            args=[rel],
            requires_confirmation=True,
            description=f"Run Python script '{rel}' in '{ws.name}'",
        )

    def build_npm_command(self, action: str, workspace: str = ".") -> CommandSpec:
        """Validate 'npm test' or 'npm run build' only."""
        ws = self.workspace_manager.validate_workspace_path(workspace)
        act = (action or "").strip().lower()
        if act == "test":
            args = ["test"]
        elif act == "build":
            args = ["run", "build"]
        else:
            raise CommandValidationError(f"Unsupported npm action '{action}'. Only 'test' and 'build' are allowed.")

        npm_exe = shutil.which("npm.cmd") or shutil.which("npm")
        if not npm_exe:
            raise CommandValidationError("npm is not installed or not on PATH.")

        return CommandSpec(
            executable=npm_exe,
            args=args,
            requires_confirmation=True,
            description=f"Run 'npm {' '.join(args)}' in '{ws.name}'",
        )

    def build_cpp_compile_command(
        self,
        source_file: str,
        output_name: str = "program.exe",
        workspace: str = ".",
    ) -> CommandSpec:
        """Validate C++ compilation using an explicitly configured compiler."""
        if not self.cpp_compiler:
            raise CommandValidationError("No C++ compiler configured in execution.cpp_compiler.")

        compiler_exe = shutil.which(self.cpp_compiler) or (
            self.cpp_compiler if Path(self.cpp_compiler).is_file() else None
        )
        if not compiler_exe:
            raise CommandValidationError(f"Configured C++ compiler not found: '{self.cpp_compiler}'.")

        ws = self.workspace_manager.validate_workspace_path(workspace)
        src = self.workspace_manager.validate_workspace_path(source_file, base_workspace=ws)
        if src.suffix.lower() not in {".cpp", ".cc", ".cxx"} or not src.is_file():
            raise CommandValidationError(f"Invalid C++ source file: '{source_file}'.")

        out_clean = self._validate_token(output_name)
        if any(sep in out_clean for sep in ("/", "\\")):
            raise CommandValidationError("output_name must be a filename without directory separators.")
        out_path = self.workspace_manager.validate_workspace_path(out_clean, base_workspace=ws)

        return CommandSpec(
            executable=compiler_exe,
            args=[str(src.relative_to(ws)), "-o", str(out_path.relative_to(ws))],
            requires_confirmation=True,
            description=f"Compile '{src.name}' to '{out_path.name}'",
        )

    def build_git_readonly_command(self, subcommand: str = "status", workspace: str = ".") -> CommandSpec:
        """Validate strictly read-only git inspection ('status', 'diff', 'log')."""
        ws = self.workspace_manager.validate_workspace_path(workspace)
        sub = (subcommand or "status").strip().lower()
        if sub == "status":
            args = ["status", "--short"]
        elif sub == "diff":
            args = ["diff", "--stat"]
        elif sub == "log":
            args = ["log", "-n", "10", "--oneline"]
        else:
            raise CommandValidationError(
                f"Git subcommand '{subcommand}' is not permitted. Allowed: status, diff, log."
            )

        git_exe = shutil.which("git")
        if not git_exe:
            raise CommandValidationError("git is not installed or not on PATH.")

        return CommandSpec(
            executable=git_exe,
            args=args,
            requires_confirmation=False,
            description=f"Run 'git {' '.join(args)}' in '{ws.name}'",
        )

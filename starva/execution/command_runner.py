"""Controlled subprocess runner with shell=False, timeouts, and process-tree cleanup."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Optional

import psutil

from starva.coding.workspace_manager import WorkspaceManager
from starva.config import ExecutionConfig
from starva.execution.command_registry import (
    CommandRegistry,
    CommandSpec,
    CommandValidationError,
)
from starva.safety.path_validator import PathValidationError
from starva.safety.permissions import PermissionLevel
from starva.tools.tool_registry import ToolDefinition, ToolRegistry, ToolResult

logger = logging.getLogger(__name__)


class CommandRunner:
    """Executes validated CommandSpecs with shell=False, timeouts, and output caps."""

    def __init__(
        self,
        workspace_manager: WorkspaceManager,
        registry: CommandRegistry,
        default_timeout: int = 30,
        max_output_chars: int = 8000,
    ) -> None:
        self.workspace_manager = workspace_manager
        self.registry = registry
        self.default_timeout = default_timeout
        self.max_output_chars = max_output_chars

    @staticmethod
    def _kill_process_tree(pid: int) -> None:
        """Terminate a process and all its children cleanly on timeout."""
        try:
            parent = psutil.Process(pid)
            children = parent.children(recursive=True)
            for child in children:
                try:
                    child.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            parent.kill()
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    def execute_spec(
        self,
        spec: CommandSpec,
        workspace: str = ".",
        confirmed: bool = False,
        timeout: Optional[int] = None,
    ) -> ToolResult:
        """Execute a validated CommandSpec if permitted/confirmed."""
        try:
            cwd = self.workspace_manager.validate_workspace_path(workspace)
        except PathValidationError as e:
            return ToolResult(success=False, message=str(e))

        if spec.requires_confirmation and not confirmed:
            return ToolResult(
                success=False,
                message=f"Confirmation required: {spec.description}.",
                requires_confirmation=True,
                confirmation_prompt=(
                    f"Running code or build commands requires approval: {spec.description}. "
                    f"Say 'Yes, run {spec.args[0] if spec.args else 'command'}' to confirm."
                ),
                confirmation_keywords=["run", spec.args[0] if spec.args else "command"],
            )

        effective_timeout = min(int(timeout or self.default_timeout), 120)
        proc = subprocess.Popen(
            [spec.executable, *spec.args],
            cwd=str(cwd),
            shell=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
        )

        try:
            stdout, stderr = proc.communicate(timeout=effective_timeout)
        except subprocess.TimeoutExpired:
            self._kill_process_tree(proc.pid)
            try:
                proc.wait(timeout=2)
            except Exception:
                pass
            return ToolResult(
                success=False,
                message=f"Command timed out after {effective_timeout}s and was terminated.",
                data={"timeout": effective_timeout},
            )

        out_clipped = (stdout or "")[: self.max_output_chars]
        err_clipped = (stderr or "")[: self.max_output_chars]
        success = proc.returncode == 0
        return ToolResult(
            success=success,
            message=f"{spec.description} exited with code {proc.returncode}.",
            data={
                "exit_code": proc.returncode,
                "stdout": out_clipped,
                "stderr": err_clipped,
            },
        )

    def run_pytest(self, target: str = ".", workspace: str = ".", confirmed: bool = False) -> ToolResult:
        try:
            spec = self.registry.build_pytest_command(target=target, workspace=workspace)
        except (CommandValidationError, PathValidationError) as e:
            return ToolResult(success=False, message=str(e))
        return self.execute_spec(spec, workspace=workspace, confirmed=confirmed)

    def run_python_script(self, script_path: str, workspace: str = ".", confirmed: bool = False) -> ToolResult:
        try:
            spec = self.registry.build_python_script_command(script_path=script_path, workspace=workspace)
        except (CommandValidationError, PathValidationError) as e:
            return ToolResult(success=False, message=str(e))
        return self.execute_spec(spec, workspace=workspace, confirmed=confirmed)

    def run_npm(self, action: str = "test", workspace: str = ".", confirmed: bool = False) -> ToolResult:
        try:
            spec = self.registry.build_npm_command(action=action, workspace=workspace)
        except (CommandValidationError, PathValidationError) as e:
            return ToolResult(success=False, message=str(e))
        return self.execute_spec(spec, workspace=workspace, confirmed=confirmed)

    def compile_cpp(
        self,
        source_file: str,
        output_name: str = "program.exe",
        workspace: str = ".",
        confirmed: bool = False,
    ) -> ToolResult:
        try:
            spec = self.registry.build_cpp_compile_command(
                source_file=source_file,
                output_name=output_name,
                workspace=workspace,
            )
        except (CommandValidationError, PathValidationError) as e:
            return ToolResult(success=False, message=str(e))
        return self.execute_spec(spec, workspace=workspace, confirmed=confirmed)

    def run_git_readonly(self, subcommand: str = "status", workspace: str = ".") -> ToolResult:
        try:
            spec = self.registry.build_git_readonly_command(subcommand=subcommand, workspace=workspace)
        except (CommandValidationError, PathValidationError) as e:
            return ToolResult(success=False, message=str(e))
        return self.execute_spec(spec, workspace=workspace, confirmed=True)


def register_execution_tools(
    registry: ToolRegistry,
    exec_config: ExecutionConfig,
    workspace_manager: WorkspaceManager,
) -> CommandRunner:
    """Register controlled execution tools into `registry`."""
    cmd_reg = CommandRegistry(workspace_manager, cpp_compiler=exec_config.cpp_compiler)
    runner = CommandRunner(
        workspace_manager=workspace_manager,
        registry=cmd_reg,
        default_timeout=exec_config.default_timeout,
        max_output_chars=exec_config.max_output_chars,
    )

    registry.register(ToolDefinition(
        name="run_pytest",
        description="Run pytest on an authorized workspace (requires user confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "target": {"type": "string", "description": "Test file or directory."},
                "workspace": {"type": "string", "description": "Authorized workspace path."},
            },
            "required": [],
        },
        permission_level=PermissionLevel.HIGH,
        handler=runner.run_pytest,
    ))

    registry.register(ToolDefinition(
        name="run_python_script",
        description="Run a Python script inside an authorized workspace (requires user confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "script_path": {"type": "string", "description": "Script path inside workspace."},
                "workspace": {"type": "string", "description": "Authorized workspace path."},
            },
            "required": ["script_path"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=runner.run_python_script,
    ))

    registry.register(ToolDefinition(
        name="run_git_readonly",
        description="Run read-only git inspection ('status', 'diff', or 'log') in an authorized workspace.",
        parameters={
            "type": "object",
            "properties": {
                "subcommand": {"type": "string", "description": "'status', 'diff', or 'log'."},
                "workspace": {"type": "string", "description": "Authorized workspace path."},
            },
            "required": [],
        },
        permission_level=PermissionLevel.LOW,
        handler=runner.run_git_readonly,
    ))

    registry.register(ToolDefinition(
        name="run_npm",
        description="Run 'npm test' or 'npm run build' in an authorized workspace (requires user confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "description": "'test' or 'build'."},
                "workspace": {"type": "string", "description": "Authorized workspace path."},
            },
            "required": ["action"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=runner.run_npm,
    ))

    registry.register(ToolDefinition(
        name="compile_cpp",
        description="Compile a C++ file using the configured compiler (requires user confirmation).",
        parameters={
            "type": "object",
            "properties": {
                "source_file": {"type": "string", "description": "C++ source file inside workspace."},
                "output_name": {"type": "string", "description": "Output executable filename."},
                "workspace": {"type": "string", "description": "Authorized workspace path."},
            },
            "required": ["source_file"],
        },
        permission_level=PermissionLevel.HIGH,
        handler=runner.compile_cpp,
    ))

    return runner

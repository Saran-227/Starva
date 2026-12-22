"""Bounded sequential task executor preventing infinite tool-calling loops."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

from starva.planning.task_planner import PlanStep, TaskPlan
from starva.tools.tool_registry import ToolResult


@dataclass
class ExecutionReport:
    """Summary of a bounded TaskPlan execution."""
    completed: bool
    iterations_used: int
    steps: List[PlanStep] = field(default_factory=list)
    pending_confirmation_prompt: Optional[str] = None
    summary: str = ""


class TaskExecutor:
    """Executes TaskPlan steps sequentially with iteration and timeout bounds."""

    def __init__(
        self,
        max_iterations: int = 12,
        step_timeout: int = 60,
    ) -> None:
        self.max_iterations = max_iterations
        self.step_timeout = step_timeout

    def execute_plan(
        self,
        plan: TaskPlan,
        tool_executor: Callable[[str, dict], ToolResult],
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> ExecutionReport:
        """Execute steps sequentially within max_iterations and timeout limits."""
        if plan.clarification_needed:
            return ExecutionReport(
                completed=False,
                iterations_used=0,
                steps=plan.steps,
                summary=plan.clarification_needed,
            )

        iterations = 0
        start_time = time.monotonic()

        for step in plan.steps:
            if iterations >= self.max_iterations:
                return ExecutionReport(
                    completed=False,
                    iterations_used=iterations,
                    steps=plan.steps,
                    summary=f"Stopped: reached maximum planner iteration limit ({self.max_iterations}).",
                )

            if (time.monotonic() - start_time) > self.step_timeout * max(1, len(plan.steps)):
                return ExecutionReport(
                    completed=False,
                    iterations_used=iterations,
                    steps=plan.steps,
                    summary="Stopped: planner execution timeout exceeded.",
                )

            iterations += 1
            if on_progress:
                try:
                    on_progress(step.description)
                except Exception:
                    pass

            result = tool_executor(step.tool_name, step.arguments)
            step.result_message = result.message

            if result.requires_confirmation:
                step.status = "needs_confirmation"
                return ExecutionReport(
                    completed=False,
                    iterations_used=iterations,
                    steps=plan.steps,
                    pending_confirmation_prompt=result.confirmation_prompt or result.message,
                    summary=result.confirmation_prompt or result.message,
                )

            if result.success:
                step.status = "done"
            else:
                step.status = "failed"
                return ExecutionReport(
                    completed=False,
                    iterations_used=iterations,
                    steps=plan.steps,
                    summary=f"Step '{step.tool_name}' failed: {result.message}",
                )

        return ExecutionReport(
            completed=True,
            iterations_used=iterations,
            steps=plan.steps,
            summary=f"Completed {len(plan.steps)} step(s).",
        )

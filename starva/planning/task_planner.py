"""Bounded sequential task planner for multi-step STARVA operations."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class PlanStep:
    """A single bounded step in a multi-step execution plan."""
    step_id: int
    description: str
    tool_name: str
    arguments: Dict[str, Any] = field(default_factory=dict)
    status: str = "pending"  # pending, done, failed, needs_confirmation
    result_message: str = ""


@dataclass
class TaskPlan:
    """Ordered list of bounded steps for a user request."""
    goal: str
    steps: List[PlanStep] = field(default_factory=list)
    clarification_needed: Optional[str] = None


class TaskPlanner:
    """Creates bounded step-by-step plans with strict step limits."""

    def __init__(self, max_steps: int = 8) -> None:
        self.max_steps = max_steps

    def build_plan_from_calls(
        self,
        goal: str,
        tool_calls: List[Dict[str, Any]],
    ) -> TaskPlan:
        """Convert structured tool calls into a bounded TaskPlan."""
        steps: List[PlanStep] = []
        for idx, call in enumerate(tool_calls[: self.max_steps], start=1):
            func = call.get("function", {})
            name = str(func.get("name", "")).strip()
            raw_args = func.get("arguments", {})
            if isinstance(raw_args, str):
                try:
                    args = json.loads(raw_args)
                except json.JSONDecodeError:
                    args = {}
            elif isinstance(raw_args, dict):
                args = dict(raw_args)
            else:
                args = {}

            steps.append(
                PlanStep(
                    step_id=idx,
                    description=f"Execute {name}",
                    tool_name=name,
                    arguments=args,
                )
            )
        return TaskPlan(goal=goal, steps=steps)

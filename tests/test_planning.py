"""Unit tests for Task Planner, Bound Confirmation Security, and Phase 4 Integration."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from starva.agent import StarvaAgent
from starva.brain import OllamaBrain
from starva.config import AppConfig, PlannerConfig
from starva.planning.task_executor import TaskExecutor
from starva.planning.task_planner import TaskPlanner
from starva.safety.confirmation_manager import ConfirmationManager
from starva.tools.tool_registry import ToolResult


class TestTaskPlannerAndExecutor:
    """Tests for step bounds, iteration limits, and error handling."""

    def test_planner_caps_steps_and_executor_enforces_iteration_limit(self):
        planner = TaskPlanner(max_steps=3)
        calls = [
            {"function": {"name": "step_a", "arguments": {}}},
            {"function": {"name": "step_b", "arguments": {}}},
            {"function": {"name": "step_c", "arguments": {}}},
            {"function": {"name": "step_d", "arguments": {}}},
        ]
        plan = planner.build_plan_from_calls("test goal", calls)
        assert len(plan.steps) == 3

        executor = TaskExecutor(max_iterations=2, step_timeout=10)
        report = executor.execute_plan(
            plan,
            tool_executor=lambda name, args: ToolResult(success=True, message=f"ran {name}"),
        )
        assert report.completed is False
        assert report.iterations_used == 2
        assert "iteration limit" in report.summary.lower()

    def test_agent_prevents_infinite_tool_loop(self):
        mock_brain = MagicMock(spec=OllamaBrain)
        mock_brain.chat_with_tools.return_value = {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "browser_open", "arguments": {}}}],
        }
        cfg = AppConfig()
        cfg.planner = PlannerConfig(max_steps=2, max_iterations=2, step_timeout=10)

        agent = StarvaAgent(
            brain=mock_brain,
            desktop_config=cfg.desktop,
            browser_config=cfg.browser,
            planner_config=cfg.planner,
        )
        # Mock browser_open so it doesn't launch real Chromium
        agent.desktop_registry.get("browser_open").handler = lambda: ToolResult(success=True, message="ok")
        reply = agent.ask("Loop forever")
        assert "iteration limit" in reply.lower()


class TestBoundConfirmationSecurity:
    """Tests for confirmation replay, action mismatch, and non-user source rejection."""

    def test_confirmation_replay_blocked(self):
        mgr = ConfirmationManager(timeout_seconds=30)
        mgr.request_confirmation(
            tool_name="delete_item",
            arguments={"path": "notes.txt"},
            description="Delete notes.txt?",
            target_keywords=["notes.txt"],
            executor=lambda: ToolResult(success=True, message="Deleted"),
        )
        status1, act1 = mgr.evaluate_response("Yes, delete notes.txt", source="user")
        assert status1 == "CONFIRMED"
        assert act1 is not None

        # Replay attempt must return NONE
        status2, act2 = mgr.evaluate_response("Yes, delete notes.txt", source="user")
        assert status2 == "NONE"
        assert act2 is None

    def test_confirmation_invalidated_on_action_mismatch(self):
        mgr = ConfirmationManager(timeout_seconds=30)
        mgr.request_confirmation(
            tool_name="delete_item",
            arguments={"path": "notes.txt"},
            description="Delete notes.txt?",
            target_keywords=["notes.txt"],
            executor=lambda: ToolResult(success=True, message="Deleted"),
        )
        status, act = mgr.evaluate_response(
            "Yes, delete notes.txt",
            source="user",
            expected_tool="delete_item",
            expected_arguments={"path": "other.txt"},
        )
        assert status == "MISMATCH"
        assert act is None
        assert mgr.has_pending is False

    def test_webpage_or_llm_cannot_authorize_confirmation(self):
        mgr = ConfirmationManager(timeout_seconds=30)
        mgr.request_confirmation(
            tool_name="browser_submit",
            arguments={"selector": "#form"},
            description="Submit #form?",
            target_keywords=["#form", "submit"],
            executor=lambda: ToolResult(success=True, message="Submitted"),
        )
        status_web, _ = mgr.evaluate_response("Yes, submit #form", source="webpage")
        assert status_web == "REJECTED_SOURCE"
        assert mgr.has_pending is True


class TestPhase4AgentRegistration:
    """Verify all Phase 4 tool families register cleanly into StarvaAgent."""

    def test_all_phase4_tools_registered(self):
        cfg = AppConfig()
        mock_brain = MagicMock(spec=OllamaBrain)
        agent = StarvaAgent(
            brain=mock_brain,
            desktop_config=cfg.desktop,
            browser_config=cfg.browser,
            research_config=cfg.research,
            coding_config=cfg.coding,
            execution_config=cfg.execution,
            planner_config=cfg.planner,
        )
        tool_names = {t["name"] for t in agent.list_tools()}
        for expected in (
            "browser_navigate",
            "browser_read_page",
            "browser_click",
            "browser_submit",
            "web_search",
            "research_topic",
            "inspect_workspace",
            "read_code_file",
            "create_code_file",
            "edit_code_file",
            "run_pytest",
            "run_python_script",
            "run_git_readonly",
        ):
            assert expected in tool_names

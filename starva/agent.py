"""Agent foundation, conversational loop, and tool execution for STARVA."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Dict, Generator, List, Optional, Union

from starva.brain import BrainError, OllamaBrain
from starva.browser.browser_tools import register_browser_tools
from starva.coding.coding_agent import register_coding_tools
from starva.coding.workspace_manager import WorkspaceManager
from starva.config import (
    BrowserConfig,
    CodingConfig,
    DesktopConfig,
    ExecutionConfig,
    PlannerConfig,
    ResearchConfig,
)
from starva.execution.command_runner import register_execution_tools
from starva.planning.task_executor import TaskExecutor
from starva.planning.task_planner import TaskPlanner
from starva.research.research_agent import register_research_tools
from starva.safety.confirmation_manager import ConfirmationManager
from starva.safety.permissions import PermissionDeniedError, PermissionLevel, PermissionPolicy
from starva.security import SecurityPolicy
from starva.tools.desktop import build_desktop_tool_registry
from starva.tools.tool_registry import ToolDefinition, ToolRegistry, ToolResult

logger = logging.getLogger(__name__)


class StarvaAgent:
    """Core autonomous agent coordinating conversation history, AI brain, and desktop tools."""

    def __init__(
        self,
        brain: OllamaBrain,
        system_prompt: Optional[str] = None,
        max_history_turns: int = 20,
        name: str = "STARVA",
        desktop_config: Optional[DesktopConfig] = None,
        tool_registry: Optional[ToolRegistry] = None,
        browser_config: Optional[BrowserConfig] = None,
        research_config: Optional[ResearchConfig] = None,
        coding_config: Optional[CodingConfig] = None,
        execution_config: Optional[ExecutionConfig] = None,
        planner_config: Optional[PlannerConfig] = None,
    ) -> None:
        self.brain = brain
        self.name = name
        self.max_history_turns = max_history_turns
        self.system_prompt = system_prompt or (
            "You are STARVA, an intelligent, helpful, and concise local AI desktop "
            "assistant running completely offline on Windows. Answer questions clearly "
            "and assist the user with their tasks."
        )
        self._history: List[Dict[str, Any]] = []
        self._tool_registry: Dict[str, Dict[str, Any]] = {}

        self.desktop_config = desktop_config
        self.use_tools = (
            bool(desktop_config and desktop_config.enabled)
            or bool(browser_config and browser_config.enabled)
            or bool(research_config and research_config.enabled)
            or bool(coding_config and coding_config.enabled)
            or bool(execution_config and execution_config.enabled)
            or (tool_registry is not None)
        )
        self.permission_policy = PermissionPolicy(
            require_confirmation_for_moderate=(
                desktop_config.require_confirmation_for_moderate if desktop_config else False
            )
        )
        self.confirmation_manager = ConfirmationManager(
            timeout_seconds=(desktop_config.confirmation_timeout if desktop_config else 30)
        )
        self.desktop_registry: Optional[ToolRegistry] = tool_registry
        if self.desktop_registry is None and self.use_tools:
            self.desktop_registry = (
                build_desktop_tool_registry(desktop_config)
                if (desktop_config and desktop_config.enabled)
                else ToolRegistry()
            )

        if self.desktop_registry is not None:
            if browser_config and browser_config.enabled:
                self._browser_manager = register_browser_tools(self.desktop_registry, browser_config)
            else:
                self._browser_manager = None
            if research_config and research_config.enabled:
                register_research_tools(self.desktop_registry, research_config)
            ws_mgr = WorkspaceManager(
                coding_config.authorized_workspaces if coding_config else None
            )
            if coding_config and coding_config.enabled:
                register_coding_tools(self.desktop_registry, coding_config)
            if execution_config and execution_config.enabled:
                register_execution_tools(self.desktop_registry, execution_config, ws_mgr)
        else:
            self._browser_manager = None

        p_cfg = planner_config or PlannerConfig()
        self.task_planner = TaskPlanner(max_steps=p_cfg.max_steps)
        self.task_executor = TaskExecutor(
            max_iterations=p_cfg.max_iterations,
            step_timeout=p_cfg.step_timeout,
        )

        self.reset_history()

    def reset_history(self) -> None:
        """Reset conversation history while preserving system instructions."""
        prompt = self.system_prompt
        if self.use_tools:
            prompt = (
                f"{self.system_prompt}\n"
                "You have access to structured Windows desktop and local file tools. "
                "When the user asks you to perform a computer or file operation, call the appropriate tool "
                "with structured arguments and report the actual result concisely."
            )
        self._history = [{"role": "system", "content": prompt}]
        logger.debug("Conversation history reset for agent %s", self.name)

    def get_history(self, include_system: bool = False) -> List[Dict[str, Any]]:
        """Return a copy of the conversation history."""
        if include_system:
            return list(self._history)
        return [msg for msg in self._history if msg.get("role") != "system"]

    @property
    def turn_count(self) -> int:
        """Return the number of user turns completed in this session."""
        return sum(1 for m in self._history if m.get("role") == "user")

    def register_tool(self, name: str, description: str, handler: Callable[..., Any]) -> None:
        """Register an authorized tool (Phase 1 compatibility + ToolRegistry)."""
        self._tool_registry[name] = {
            "name": name,
            "description": description,
            "handler": handler,
        }
        logger.info("Tool '%s' registered with STARVA agent.", name)

    def list_tools(self) -> List[Dict[str, str]]:
        """List currently registered tools."""
        items = [
            {"name": t["name"], "description": t["description"]}
            for t in self._tool_registry.values()
        ]
        if self.desktop_registry is not None:
            items.extend(self.desktop_registry.list_tools())
        return items

    def _prune_history(self) -> None:
        """Ensure conversation history does not exceed max_history_turns."""
        non_system = [m for m in self._history if m.get("role") != "system"]
        max_messages = self.max_history_turns * 2
        if len(non_system) > max_messages:
            kept = non_system[-max_messages:]
            self._history = [self._history[0]] + kept
            logger.debug("History pruned to %d messages.", len(self._history))

    @staticmethod
    def _wrap_response(text: str, stream: bool) -> Union[str, Generator[str, None, None]]:
        if stream:
            def _gen() -> Generator[str, None, None]:
                yield text
            return _gen()
        return text

    def _execute_tool_with_policy(self, tool_name: str, arguments: Dict[str, Any]) -> ToolResult:
        """Validate permissions and execute a desktop/file tool."""
        assert self.desktop_registry is not None
        tool_def: Optional[ToolDefinition] = self.desktop_registry.get(tool_name)
        if tool_def is None:
            return ToolResult(success=False, message=f"Tool '{tool_name}' is not registered.")

        try:
            decision = self.permission_policy.evaluate(
                tool_def.permission_level,
                will_overwrite=bool(arguments.get("overwrite", False)),
            )
        except PermissionDeniedError as e:
            return ToolResult(success=False, message=str(e))

        # Execute tool (high-risk tools return requires_confirmation=True when confirmed=False)
        result = self.desktop_registry.execute(tool_name, arguments)

        if result.requires_confirmation:
            def _confirmed_exec() -> ToolResult:
                confirmed_args = dict(arguments)
                confirmed_args["confirmed"] = True
                return self.desktop_registry.execute(tool_name, confirmed_args)  # type: ignore[union-attr]

            self.confirmation_manager.request_confirmation(
                tool_name=tool_name,
                arguments=arguments,
                description=result.confirmation_prompt or result.message,
                target_keywords=result.confirmation_keywords,
                executor=_confirmed_exec,
            )
            return result

        if not result.success:
            return result

        if decision == "CONFIRM" and not arguments.get("confirmed", False):
            def _mod_confirmed_exec() -> ToolResult:
                return self.desktop_registry.execute(tool_name, arguments)  # type: ignore[union-attr]

            self.confirmation_manager.request_confirmation(
                tool_name=tool_name,
                arguments=arguments,
                description=f"Confirm executing {tool_name}?",
                target_keywords=[tool_name],
                executor=_mod_confirmed_exec,
            )
            return ToolResult(
                success=False,
                message=f"Confirmation required for {tool_name}.",
                requires_confirmation=True,
                confirmation_prompt=f"Please confirm: say 'Yes, {tool_name}' to proceed.",
                confirmation_keywords=[tool_name],
            )

        return result

    def _run_tool_loop(self) -> str:
        """Send conversation + tool schemas to Ollama and execute bounded planned steps."""
        assert self.desktop_registry is not None
        ollama_tools = self.desktop_registry.to_ollama_tools()
        total_iterations = 0
        max_rounds = max(1, min(self.task_executor.max_iterations, 6))

        for _ in range(max_rounds + 1):
            if total_iterations >= self.task_executor.max_iterations:
                return f"Stopped: reached maximum planner iteration limit ({self.task_executor.max_iterations})."

            assistant_msg = self.brain.chat_with_tools(self._history, tools=ollama_tools)
            tool_calls = assistant_msg.get("tool_calls") or []
            content = (assistant_msg.get("content") or "").strip()

            if not tool_calls:
                self._history.append({"role": "assistant", "content": content})
                return content

            self._history.append(assistant_msg)
            plan = self.task_planner.build_plan_from_calls(goal="user_request", tool_calls=tool_calls)

            pending_prompt: Optional[str] = None
            for step in plan.steps:
                if total_iterations >= self.task_executor.max_iterations:
                    return f"Stopped: reached maximum planner iteration limit ({self.task_executor.max_iterations})."
                total_iterations += 1

                logger.info("Executing planned step %d: '%s' args=%s", step.step_id, step.tool_name, step.arguments)
                result = self._execute_tool_with_policy(step.tool_name, step.arguments)

                if result.requires_confirmation:
                    pending_prompt = result.confirmation_prompt or result.message

                tool_payload = {
                    "success": result.success,
                    "message": result.message,
                    "data": result.data,
                }
                self._history.append({
                    "role": "tool",
                    "content": json.dumps(tool_payload),
                })

            if pending_prompt:
                self._history.append({"role": "assistant", "content": pending_prompt})
                return pending_prompt

        return "Completed requested operations."

    def ask(
        self,
        user_input: str,
        stream: bool = False,
    ) -> Union[str, Generator[str, None, None]]:
        """Process user instruction, validate security/confirmations, and respond."""
        cleaned_input = SecurityPolicy.sanitize_input(user_input)
        if not cleaned_input:
            return self._wrap_response("Please provide a non-empty message.", stream)

        is_safe, reason = SecurityPolicy.is_safe_prompt(cleaned_input)
        if not is_safe:
            logger.warning("Safety violation blocked: %s", reason)
            return self._wrap_response(f"Security Notice: {reason}", stream)

        # Check pending high-risk confirmation first
        if self.confirmation_manager.has_pending or self.confirmation_manager._pending is not None:
            status, pending = self.confirmation_manager.evaluate_response(cleaned_input)
            if status == "CONFIRMED" and pending is not None:
                result: ToolResult = pending.executor()
                msg = result.message
                self._history.append({"role": "user", "content": cleaned_input})
                self._history.append({"role": "assistant", "content": msg})
                return self._wrap_response(msg, stream)
            elif status == "CANCELLED":
                msg = "Action cancelled."
                self._history.append({"role": "user", "content": cleaned_input})
                self._history.append({"role": "assistant", "content": msg})
                return self._wrap_response(msg, stream)
            elif status == "EXPIRED":
                return self._wrap_response(
                    "That confirmation request expired. Please ask again if you still want me to do it.",
                    stream,
                )
            elif status == "AMBIGUOUS" and pending is not None:
                norm_tokens = set(cleaned_input.lower().strip(".,!? ").split())
                if norm_tokens & {"yes", "yeah", "yep", "ok", "okay", "sure", "confirm"}:
                    return self._wrap_response(
                        f"Please confirm unambiguously. {pending.description}",
                        stream,
                    )
                # Unrelated new request: clear stale pending action and continue
                self.confirmation_manager.clear()

        self._history.append({"role": "user", "content": cleaned_input})
        self._prune_history()
        logger.info("Processing user turn %d: '%s'", self.turn_count, cleaned_input[:60])

        if self.use_tools and self.desktop_registry is not None:
            try:
                reply = self._run_tool_loop()
                return self._wrap_response(reply, stream)
            except BrainError as e:
                logger.error("Brain error during tool chat: %s", e)
                if self._history and self._history[-1].get("role") == "user":
                    self._history.pop()
                raise

        if stream:
            return self._stream_and_record()

        try:
            response_text = self.brain.chat(self._history, stream=False)
            assert isinstance(response_text, str)
            self._history.append({"role": "assistant", "content": response_text})
            return response_text
        except BrainError as e:
            logger.error("Brain error during chat: %s", e)
            if self._history and self._history[-1].get("role") == "user":
                self._history.pop()
            raise

    def _stream_and_record(self) -> Generator[str, None, None]:
        """Stream tokens from the brain and save the final message to history."""
        accumulated: List[str] = []
        try:
            token_gen = self.brain.chat(self._history, stream=True)
            for token in token_gen:
                accumulated.append(token)
                yield token

            full_response = "".join(accumulated)
            self._history.append({"role": "assistant", "content": full_response})
        except BrainError as e:
            logger.error("Brain error during streaming chat: %s", e)
            if self._history and self._history[-1].get("role") == "user":
                self._history.pop()
            raise

    def close(self) -> None:
        """Release any active Phase 4 resources (e.g., Playwright browser session)."""
        if getattr(self, "_browser_manager", None) is not None:
            try:
                self._browser_manager.close_session()
            except Exception as e:
                logger.warning("Error closing browser session during agent shutdown: %s", e)

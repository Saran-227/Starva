"""Agent foundation and conversational loop for STARVA."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple, Union

from starva.brain import BrainError, OllamaBrain
from starva.security import SecurityPolicy

logger = logging.getLogger(__name__)


class StarvaAgent:
    """Core autonomous agent coordinating between conversation history and the AI brain."""

    def __init__(
        self,
        brain: OllamaBrain,
        system_prompt: Optional[str] = None,
        max_history_turns: int = 20,
        name: str = "STARVA",
    ) -> None:
        self.brain = brain
        self.name = name
        self.max_history_turns = max_history_turns
        self.system_prompt = system_prompt or (
            "You are STARVA, an intelligent, helpful, and concise local AI desktop "
            "assistant running completely offline on Windows. Answer questions clearly "
            "and assist the user with their tasks."
        )
        self._history: List[Dict[str, str]] = []
        self._tool_registry: Dict[str, Dict[str, Any]] = {}
        self.reset_history()

    def reset_history(self) -> None:
        """Reset conversation history while preserving system instructions."""
        self._history = [{"role": "system", "content": self.system_prompt}]
        logger.debug("Conversation history reset for agent %s", self.name)

    def get_history(self, include_system: bool = False) -> List[Dict[str, str]]:
        """Return a copy of the conversation history."""
        if include_system:
            return list(self._history)
        return [msg for msg in self._history if msg.get("role") != "system"]

    @property
    def turn_count(self) -> int:
        """Return the number of user turns completed in this session."""
        return sum(1 for m in self._history if m.get("role") == "user")

    def register_tool(self, name: str, description: str, handler: Callable[..., Any]) -> None:
        """Register an authorized tool for future tool calling phases.
        
        Note: Tools are registered explicitly with defined schemas.
        Unrestricted execution is strictly prevented.
        """
        self._tool_registry[name] = {
            "name": name,
            "description": description,
            "handler": handler,
        }
        logger.info("Tool '%s' registered with STARVA agent.", name)

    def list_tools(self) -> List[Dict[str, str]]:
        """List currently registered tools."""
        return [
            {"name": t["name"], "description": t["description"]}
            for t in self._tool_registry.values()
        ]

    def _prune_history(self) -> None:
        """Ensure conversation history does not exceed max_history_turns.
        
        Always retains the system prompt at index 0.
        """
        non_system = [m for m in self._history if m.get("role") != "system"]
        max_messages = self.max_history_turns * 2  # user + assistant pairs
        if len(non_system) > max_messages:
            kept = non_system[-max_messages:]
            self._history = [self._history[0]] + kept
            logger.debug("History pruned to %d messages.", len(self._history))

    def ask(
        self,
        user_input: str,
        stream: bool = False,
    ) -> Union[str, Generator[str, None, None]]:
        """Process user instruction and generate AI response.
        
        Args:
            user_input: User instruction or question.
            stream: Whether to stream tokens.
            
        Returns:
            str if stream=False, Generator[str, None, None] if stream=True.
        """
        cleaned_input = SecurityPolicy.sanitize_input(user_input)
        if not cleaned_input:
            if stream:
                def _empty_gen() -> Generator[str, None, None]:
                    yield "Please provide a non-empty message."
                return _empty_gen()
            return "Please provide a non-empty message."

        is_safe, reason = SecurityPolicy.is_safe_prompt(cleaned_input)
        if not is_safe:
            logger.warning("Safety violation blocked: %s", reason)
            safe_msg = f"Security Notice: {reason}"
            if stream:
                def _blocked_gen() -> Generator[str, None, None]:
                    yield safe_msg
                return _blocked_gen()
            return safe_msg

        # Add user message to history
        self._history.append({"role": "user", "content": cleaned_input})
        self._prune_history()

        logger.info("Processing user turn %d: '%s'", self.turn_count, cleaned_input[:60])

        if stream:
            return self._stream_and_record()
        else:
            try:
                response_text = self.brain.chat(self._history, stream=False)
                assert isinstance(response_text, str)
                self._history.append({"role": "assistant", "content": response_text})
                return response_text
            except BrainError as e:
                logger.error("Brain error during chat: %s", e)
                # Remove the user message if it failed completely, so context stays consistent
                if self._history and self._history[-1]["role"] == "user":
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
            if self._history and self._history[-1]["role"] == "user":
                self._history.pop()
            raise


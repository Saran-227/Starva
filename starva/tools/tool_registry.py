"""Structured tool registry and execution results for STARVA."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from starva.safety.permissions import PermissionLevel

logger = logging.getLogger(__name__)


@dataclass
class ToolResult:
    """Structured outcome returned by every STARVA desktop/file tool."""
    success: bool
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    requires_confirmation: bool = False
    confirmation_prompt: str = ""
    confirmation_keywords: List[str] = field(default_factory=list)


@dataclass
class ToolDefinition:
    """Schema and handler for a registered STARVA tool."""
    name: str
    description: str
    parameters: Dict[str, Any]
    permission_level: PermissionLevel
    handler: Callable[..., ToolResult]


class ToolRegistry:
    """Central registry of authorized structured tools."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolDefinition] = {}

    def register(self, tool: ToolDefinition) -> None:
        """Register a validated tool definition."""
        self._tools[tool.name] = tool
        logger.debug("Registered tool '%s' (level=%s).", tool.name, tool.permission_level.name)

    def get(self, name: str) -> Optional[ToolDefinition]:
        """Look up a tool by exact name."""
        return self._tools.get(name)

    def list_tools(self) -> List[Dict[str, str]]:
        """Return summary list of registered tools."""
        return [
            {
                "name": t.name,
                "description": t.description,
                "permission_level": t.permission_level.name,
            }
            for t in self._tools.values()
        ]

    def to_ollama_tools(self) -> List[Dict[str, Any]]:
        """Serialize registered tools into Ollama /api/chat tool schema format."""
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def execute(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> ToolResult:
        """Execute a registered tool with structured arguments."""
        tool = self.get(name)
        if tool is None:
            return ToolResult(success=False, message=f"Unknown tool: '{name}'.")

        args = arguments or {}
        try:
            return tool.handler(**args)
        except TypeError as e:
            logger.warning("Invalid arguments for tool '%s': %s", name, e)
            return ToolResult(success=False, message=f"Invalid arguments for '{name}': {e}")
        except Exception as e:
            logger.exception("Tool '%s' raised unexpected error: %s", name, e)
            return ToolResult(success=False, message=f"Tool '{name}' failed: {e}")

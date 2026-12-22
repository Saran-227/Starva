"""Unambiguous, bound, single-use confirmation manager for sensitive STARVA actions."""

from __future__ import annotations

import hashlib
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


AFFIRMATIVE_WORDS = {"yes", "yeah", "yep", "confirm", "confirmed", "proceed", "go ahead", "do it", "approved"}
NEGATIVE_WORDS = {"no", "nope", "cancel", "stop", "abort", "nevermind", "never mind", "dont", "don't"}


def compute_action_signature(tool_name: str, arguments: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 signature binding tool_name and arguments."""
    canonical = json.dumps(
        {"tool": tool_name, "args": arguments},
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass
class PendingAction:
    """Represents a sensitive operation bound to exact arguments and awaiting approval."""
    action_id: str
    action_signature: str
    tool_name: str
    arguments: Dict[str, Any]
    description: str
    target_keywords: List[str]
    executor: Callable[[], Any]
    consumed: bool = False
    created_at: float = field(default_factory=time.monotonic)
    expires_at: float = field(default_factory=lambda: time.monotonic() + 30.0)

    def is_expired(self, now: Optional[float] = None) -> bool:
        current = time.monotonic() if now is None else now
        return current > self.expires_at

    def matches_action(self, tool_name: str, arguments: Dict[str, Any]) -> bool:
        """Verify that the action and arguments have not changed since approval request."""
        return self.action_signature == compute_action_signature(tool_name, arguments)


class ConfirmationManager:
    """Manages a single bound, expiring, single-use pending confirmation."""

    def __init__(self, timeout_seconds: int = 30) -> None:
        self.timeout_seconds = timeout_seconds
        self._pending: Optional[PendingAction] = None

    @property
    def has_pending(self) -> bool:
        if self._pending is None or self._pending.consumed:
            self._pending = None
            return False
        if self._pending.is_expired():
            self._pending = None
            return False
        return True

    @property
    def pending_action(self) -> Optional[PendingAction]:
        if self.has_pending:
            return self._pending
        return None

    def request_confirmation(
        self,
        tool_name: str,
        arguments: Dict[str, Any],
        description: str,
        target_keywords: List[str],
        executor: Callable[[], Any],
    ) -> PendingAction:
        """Register a new bound pending action (invalidates any previous pending action)."""
        now = time.monotonic()
        cleaned_keywords = [k.lower().strip() for k in target_keywords if k and k.strip()]
        sig = compute_action_signature(tool_name, arguments)
        action = PendingAction(
            action_id=str(uuid.uuid4())[:8],
            action_signature=sig,
            tool_name=tool_name,
            arguments=dict(arguments),
            description=description,
            target_keywords=cleaned_keywords,
            executor=executor,
            consumed=False,
            created_at=now,
            expires_at=now + self.timeout_seconds,
        )
        self._pending = action
        return action

    def clear(self) -> None:
        """Invalidate and clear any pending confirmation."""
        self._pending = None

    @staticmethod
    def _normalize(text: str) -> str:
        cleaned = re.sub(r"[^\w\s.\-]", " ", text.lower())
        return re.sub(r"\s+", " ", cleaned).strip()

    def evaluate_response(
        self,
        user_text: str,
        source: str = "user",
        expected_tool: Optional[str] = None,
        expected_arguments: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, Optional[PendingAction]]:
        """Evaluate direct user input against the active pending action.

        Rejects non-user sources (webpage/LLM text cannot authorize actions),
        enforces expiration, prevents replay via single-use consumption, and
        invalidates approval if expected tool/arguments do not match.
        """
        if source != "user":
            return "REJECTED_SOURCE", self._pending

        if self._pending is None or self._pending.consumed:
            self._pending = None
            return "NONE", None

        if self._pending.is_expired():
            self._pending = None
            return "EXPIRED", None

        if expected_tool is not None and expected_arguments is not None:
            if not self._pending.matches_action(expected_tool, expected_arguments):
                self._pending = None
                return "MISMATCH", None

        norm = self._normalize(user_text)
        tokens = set(norm.split())

        if any(
            (re.search(rf"\b{re.escape(neg)}\b", norm) is not None) if " " in neg else (neg in tokens)
            for neg in NEGATIVE_WORDS
        ):
            self._pending = None
            return "CANCELLED", None

        has_affirmative = any(
            (aff in norm) if " " in aff else (aff in tokens)
            for aff in AFFIRMATIVE_WORDS
        )
        if not has_affirmative:
            return "AMBIGUOUS", self._pending

        if self._pending.target_keywords:
            matched = any(kw in norm for kw in self._pending.target_keywords)
            if not matched:
                return "AMBIGUOUS", self._pending

        confirmed = self._pending
        confirmed.consumed = True
        self._pending = None
        return "CONFIRMED", confirmed

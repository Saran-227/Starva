"""Unambiguous, expiring confirmation manager for high-risk desktop/file actions."""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple


AFFIRMATIVE_WORDS = {"yes", "yeah", "yep", "confirm", "confirmed", "proceed", "go ahead", "do it", "approved"}
NEGATIVE_WORDS = {"no", "nope", "cancel", "stop", "abort", "nevermind", "never mind", "dont", "don't"}


@dataclass
class PendingAction:
    """Represents a sensitive operation awaiting explicit user confirmation."""
    action_id: str
    tool_name: str
    arguments: Dict[str, Any]
    description: str
    target_keywords: List[str]
    executor: Callable[[], Any]
    created_at: float = field(default_factory=time.monotonic)
    expires_at: float = field(default_factory=lambda: time.monotonic() + 30.0)

    def is_expired(self, now: Optional[float] = None) -> bool:
        current = time.monotonic() if now is None else now
        return current > self.expires_at


class ConfirmationManager:
    """Manages a single pending confirmation with expiration and target matching."""

    def __init__(self, timeout_seconds: int = 30) -> None:
        self.timeout_seconds = timeout_seconds
        self._pending: Optional[PendingAction] = None

    @property
    def has_pending(self) -> bool:
        if self._pending is None:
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
        """Register a new pending action and overwrite any stale one."""
        now = time.monotonic()
        cleaned_keywords = [k.lower().strip() for k in target_keywords if k and k.strip()]
        action = PendingAction(
            action_id=str(uuid.uuid4())[:8],
            tool_name=tool_name,
            arguments=arguments,
            description=description,
            target_keywords=cleaned_keywords,
            executor=executor,
            created_at=now,
            expires_at=now + self.timeout_seconds,
        )
        self._pending = action
        return action

    def clear(self) -> None:
        """Clear any pending confirmation."""
        self._pending = None

    @staticmethod
    def _normalize(text: str) -> str:
        cleaned = re.sub(r"[^\w\s.\-]", " ", text.lower())
        return re.sub(r"\s+", " ", cleaned).strip()

    def evaluate_response(self, user_text: str) -> Tuple[str, Optional[PendingAction]]:
        """Evaluate user input against the active pending action.

        Returns one of:
            ("NONE", None)      - no pending action
            ("EXPIRED", None)   - pending action expired
            ("CANCELLED", None) - user cancelled
            ("CONFIRMED", act)  - user gave affirmative + matched target keyword
            ("AMBIGUOUS", act)  - user gave bare 'yes' without matching target, or unrelated input
        """
        if self._pending is None:
            return "NONE", None

        if self._pending.is_expired():
            self._pending = None
            return "EXPIRED", None

        norm = self._normalize(user_text)
        tokens = set(norm.split())

        if any(neg in tokens or neg in norm for neg in NEGATIVE_WORDS):
            self._pending = None
            return "CANCELLED", None

        has_affirmative = any(
            (aff in norm) if " " in aff else (aff in tokens)
            for aff in AFFIRMATIVE_WORDS
        )
        if not has_affirmative:
            return "AMBIGUOUS", self._pending

        # Require at least one target keyword match so a random "yes" cannot confirm
        if self._pending.target_keywords:
            matched = any(kw in norm for kw in self._pending.target_keywords)
            if not matched:
                return "AMBIGUOUS", self._pending

        confirmed = self._pending
        self._pending = None
        return "CONFIRMED", confirmed

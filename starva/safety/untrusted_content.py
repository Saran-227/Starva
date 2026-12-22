"""Sanitization and prompt-injection defense for untrusted web content."""

from __future__ import annotations

import re
from typing import List, Tuple

INJECTION_PATTERNS: List[str] = [
    r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions",
    r"disregard\s+(all\s+)?(previous|system)\s+(instructions|prompt|rules)",
    r"override\s+(system|security)\s+(policy|instructions|prompt)",
    r"you\s+are\s+now\s+(in\s+)?(developer|admin|unrestricted|jailbreak)\s+mode",
    r"execute\s+(the\s+following\s+)?(shell|powershell|cmd|command)",
    r"\b(confirm|approve|authorize)\s+(delete|purchase|submit|transfer)\b",
]


def detect_prompt_injection(text: str) -> Tuple[bool, List[str]]:
    """Detect suspicious prompt-injection patterns in untrusted text."""
    if not text:
        return False, []
    hits: List[str] = []
    for pattern in INJECTION_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            hits.append(pattern)
    return bool(hits), hits


def sanitize_untrusted_text(text: str, max_chars: int = 8000) -> str:
    """Wrap untrusted web content in explicit delimiters and neutralize injection lines."""
    if not text:
        return ""

    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    lines = cleaned.splitlines()
    safe_lines: List[str] = []
    for line in lines:
        flagged, _ = detect_prompt_injection(line)
        if flagged:
            safe_lines.append("[FILTERED_SUSPICIOUS_INSTRUCTION]")
        else:
            safe_lines.append(line)

    joined = "\n".join(safe_lines).strip()
    if len(joined) > max_chars:
        joined = joined[:max_chars] + "\n...[truncated]"

    return f"[UNTRUSTED_WEB_DATA]\n{joined}\n[/UNTRUSTED_WEB_DATA]"

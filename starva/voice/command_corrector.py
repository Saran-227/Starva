"""Command-aware STT correction and disambiguation layer for STARVA."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

# Human-readable display names for canonical app_ids
DISPLAY_NAMES: Dict[str, str] = {
    "spotify": "Spotify",
    "microsoft_edge": "Microsoft Edge",
    "chrome": "Google Chrome",
    "vscode": "Visual Studio Code",
    "windows_terminal": "Windows Terminal",
    "explorer": "File Explorer",
    "notepad": "Notepad",
    "calculator": "Calculator",
    "settings": "Windows Settings",
    "taskmgr": "Task Manager",
    "powershell": "PowerShell",
    "cmd": "Command Prompt",
    "android_studio": "Android Studio",
    "pycharm": "PyCharm",
    "linkedin": "LinkedIn",
}

# Known Whisper phonetic/acoustic misrecognitions -> (canonical_app_id, confidence)
# Confidence < 0.85 triggers a conversational "Did you mean ...?" clarification.
PHONETIC_STT_FIXES: Dict[str, Tuple[str, float]] = {
    "45": ("spotify", 0.72),
    "forty five": ("spotify", 0.72),
    "forty-five": ("spotify", 0.72),
    "spot if i": ("spotify", 0.80),
    "spot a fly": ("spotify", 0.75),
    "spotty fi": ("spotify", 0.80),
    "spoti fi": ("spotify", 0.88),
    "link din": ("linkedin", 0.90),
    "linkin": ("linkedin", 0.86),
    "link in": ("linkedin", 0.78),
    "linked in": ("linkedin", 0.95),
    "link": ("linkedin", 0.65),
    "microsoft age": ("microsoft_edge", 0.82),
    "age": ("microsoft_edge", 0.68),
    "vs cold": ("vscode", 0.86),
    "we s code": ("vscode", 0.86),
    "note pad": ("notepad", 0.95),
    "calc": ("calculator", 0.95),
}

OPEN_PREFIX_RE = re.compile(
    r"^(?:(?:hey\s+)?starva[\s,]+)?(?:please\s+)?(?P<verb>open|launch|start|close|quit)\s+(?P<target>.+?)[.!?]*$",
    re.IGNORECASE,
)

HINGLISH_CMD_RE = re.compile(
    r"^(?:(?:hey\s+)?starva[\s,]+)?(?P<target>.+?)\s+(?P<hverb>kholo|chalao|open karo|start karo|band karo|close karo)[.!?]*$",
    re.IGNORECASE,
)


@dataclass
class CorrectionResult:
    """Outcome of command-aware transcription correction."""
    original_text: str
    corrected_text: str
    was_corrected: bool = False
    confidence: float = 1.0
    suggested_app: Optional[str] = None
    needs_clarification: bool = False
    clarification_prompt: str = ""


class CommandCorrector:
    """Applies context-aware correction only to command-like utterances."""

    def __init__(self, application_aliases: Optional[Dict[str, List[str]]] = None) -> None:
        self.aliases = application_aliases or {}
        self._alias_to_id: Dict[str, str] = {}
        for app_id, names in self.aliases.items():
            self._alias_to_id[app_id.lower()] = app_id
            for n in names:
                self._alias_to_id[n.lower().strip()] = app_id

    @staticmethod
    def _normalize_phrase(text: str) -> str:
        cleaned = re.sub(r"[^\w\s\-]", " ", text.lower())
        return re.sub(r"\s+", " ", cleaned).strip()

    @staticmethod
    def _display_name(app_id: str) -> str:
        return DISPLAY_NAMES.get(app_id, app_id.replace("_", " ").title())

    def _match_target(self, target_raw: str) -> Tuple[Optional[str], float]:
        """Match a spoken app target against aliases, phonetic fixes, and fuzzy similarity."""
        norm = self._normalize_phrase(target_raw)
        if not norm:
            return None, 0.0

        # 1. Exact alias match
        if norm in self._alias_to_id:
            return self._alias_to_id[norm], 1.0

        # 2. Known STT phonetic confusion map
        if norm in PHONETIC_STT_FIXES:
            return PHONETIC_STT_FIXES[norm]

        # 3. Fuzzy match against known aliases
        best_id: Optional[str] = None
        best_score = 0.0
        for alias_str, app_id in self._alias_to_id.items():
            score = difflib.SequenceMatcher(None, norm, alias_str).ratio()
            if score > best_score:
                best_score = score
                best_id = app_id

        if best_id is not None and best_score >= 0.62:
            return best_id, best_score

        return None, 0.0

    def correct(self, text: str) -> CorrectionResult:
        """Correct command-like utterances while leaving normal conversation untouched."""
        original = (text or "").strip()
        if not original:
            return CorrectionResult(original_text=original, corrected_text=original)

        verb: Optional[str] = None
        target_raw: Optional[str] = None

        m_en = OPEN_PREFIX_RE.match(original)
        if m_en:
            verb = m_en.group("verb").lower()
            target_raw = m_en.group("target").strip()
        else:
            m_hi = HINGLISH_CMD_RE.match(original)
            if m_hi:
                hverb = m_hi.group("hverb").lower()
                verb = "close" if ("band" in hverb or "close" in hverb) else "open"
                target_raw = m_hi.group("target").strip()

        if not verb or not target_raw:
            # Ordinary conversation — do not modify
            return CorrectionResult(original_text=original, corrected_text=original)

        app_id, confidence = self._match_target(target_raw)
        if not app_id:
            return CorrectionResult(original_text=original, corrected_text=original)

        display = self._display_name(app_id)
        corrected_cmd = f"{verb.capitalize()} {display}."

        # Consequential 'close' on uncertain match must always clarify
        needs_clarification = confidence < 0.85 or (verb == "close" and confidence < 0.95)
        prompt = f"Did you mean {display}?" if needs_clarification else ""

        return CorrectionResult(
            original_text=original,
            corrected_text=corrected_cmd,
            was_corrected=(self._normalize_phrase(original) != self._normalize_phrase(corrected_cmd)),
            confidence=confidence,
            suggested_app=display,
            needs_clarification=needs_clarification,
            clarification_prompt=prompt,
        )

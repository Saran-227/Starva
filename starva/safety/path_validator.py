"""Strict path validation and sandboxing for local file management."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Protected Windows system and credential folder fragments (lowercase)
PROTECTED_FRAGMENTS = (
    "\\windows",
    "\\program files",
    "\\program files (x86)",
    "\\programdata",
    "\\system32",
    "\\syswow64",
    "\\.ssh",
    "\\.aws",
    "\\.gnupg",
    "\\appdata\\local\\microsoft\\credentials",
    "\\appdata\\roaming\\microsoft\\protect",
    "\\appdata\\roaming\\microsoft\\credentials",
)


class PathValidationError(Exception):
    """Raised when a path fails security or allowlist validation."""
    pass


def default_allowed_directories() -> List[Path]:
    """Return resolved default allowed directories (Desktop, Documents, Downloads, STARVA)."""
    home = Path.home()
    candidates = [
        home / "Desktop",
        home / "OneDrive" / "Desktop",
        home / "Documents",
        home / "OneDrive" / "Documents",
        home / "Downloads",
        BASE_DIR,
    ]
    resolved: List[Path] = []
    seen = set()
    for p in candidates:
        try:
            if p.exists():
                rp = p.resolve()
                key = str(rp).lower()
                if key not in seen:
                    seen.add(key)
                    resolved.append(rp)
        except OSError:
            continue
    return resolved


class PathValidator:
    """Validates and resolves file/folder paths against an explicit allowlist."""

    def __init__(self, allowed_directories: Optional[Iterable[str | Path]] = None) -> None:
        if allowed_directories:
            self.allowed_directories = [
                Path(p).expanduser().resolve() for p in allowed_directories if str(p).strip()
            ]
        else:
            self.allowed_directories = default_allowed_directories()

        self._shortcuts = self._build_shortcuts()

    def _build_shortcuts(self) -> dict[str, Path]:
        home = Path.home()
        mapping: dict[str, Path] = {"starva": BASE_DIR.resolve(), "project": BASE_DIR.resolve()}

        for name in ("Desktop", "Documents", "Downloads"):
            onedrive = home / "OneDrive" / name
            direct = home / name
            if onedrive.exists():
                mapping[name.lower()] = onedrive.resolve()
            elif direct.exists():
                mapping[name.lower()] = direct.resolve()
            else:
                mapping[name.lower()] = direct.resolve()
        return mapping

    def resolve_and_validate(
        self,
        raw_path: str | Path,
        base_dir: Optional[str | Path] = None,
    ) -> Path:
        """Resolve a user-supplied or tool-supplied path and ensure it is allowed.

        Rejects traversal attempts, protected system/credential paths, and
        paths outside configured allowed directories.
        """
        raw_str = str(raw_path or "").strip()
        if not raw_str or "\x00" in raw_str:
            raise PathValidationError("Path cannot be empty or contain null bytes.")

        # Reject explicit parent traversal segments
        parts = Path(raw_str).parts
        if ".." in parts:
            raise PathValidationError(f"Path traversal ('..') is not allowed: '{raw_str}'")

        # Expand friendly location names (e.g. 'desktop', 'Desktop/AI Projects', 'downloads')
        normalized_slash = raw_str.replace("\\", "/")
        first_seg = normalized_slash.split("/", 1)[0].lower()
        if first_seg in self._shortcuts and not Path(raw_str).is_absolute():
            rest = normalized_slash.split("/", 1)[1] if "/" in normalized_slash else ""
            candidate = self._shortcuts[first_seg] / rest if rest else self._shortcuts[first_seg]
        elif Path(raw_str).is_absolute():
            candidate = Path(raw_str)
        elif base_dir is not None:
            base_resolved = self.resolve_and_validate(base_dir)
            candidate = base_resolved / raw_str
        else:
            # Default relative paths to STARVA project directory
            candidate = BASE_DIR / raw_str

        try:
            resolved = candidate.expanduser().resolve()
        except OSError as e:
            raise PathValidationError(f"Invalid path '{raw_str}': {e}") from e

        resolved_lower = str(resolved).lower()

        # Check protected fragments
        for frag in PROTECTED_FRAGMENTS:
            if frag in resolved_lower:
                raise PathValidationError(
                    f"Access to protected system or credential path is prohibited: '{resolved}'"
                )

        # Ensure resolved path is inside at least one allowed directory
        if not self.is_within_allowed(resolved):
            allowed_str = ", ".join(str(d) for d in self.allowed_directories)
            raise PathValidationError(
                f"Path '{resolved}' is outside allowed directories ({allowed_str})."
            )

        return resolved

    def is_within_allowed(self, resolved_path: Path) -> bool:
        """Return True if resolved_path equals or is a child of an allowed directory."""
        for allowed in self.allowed_directories:
            try:
                resolved_path.relative_to(allowed)
                return True
            except ValueError:
                continue
        return False

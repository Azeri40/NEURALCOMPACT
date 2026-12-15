"""Security helpers: path validation and secret redaction.

These functions are deliberately small and dependency-free so that they can be
reviewed line by line and unit-tested exhaustively (tests/security/).
"""

from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath
from typing import Any

from .exceptions import UnsafePathError

MAX_RELATIVE_PATH_LENGTH = 512
MAX_PATH_DEPTH = 6

# Characters never allowed in a client-supplied artifact path:
#   NUL, backslash (Windows separators), '%' (double-encoded sequences),
#   ':' (drive letters, NTFS alternate data streams), '~' (home expansion).
_FORBIDDEN_CHARS = set("\x00\\%:~")
_WINDOWS_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$", re.IGNORECASE)


def validate_relative_path(raw: str) -> PurePosixPath:
    """Validate a client-supplied artifact path *syntactically*.

    Accepts only plain relative POSIX paths such as ``spice/dc.csv``. Rejects
    absolute paths, any ``..`` or ``.`` component, hidden components, Windows
    drive or UNC forms, backslashes, percent-encoded sequences, NUL bytes and
    Windows reserved device names. Filesystem containment is checked separately
    by :func:`resolve_within`.
    """
    if not isinstance(raw, str) or not raw:
        raise UnsafePathError("Artifact path must be a non-empty relative path.")
    if len(raw) > MAX_RELATIVE_PATH_LENGTH:
        raise UnsafePathError("Artifact path is too long.")
    if any(ch in _FORBIDDEN_CHARS for ch in raw) or any(ord(ch) < 32 for ch in raw):
        raise UnsafePathError("Artifact path contains forbidden characters.")
    if raw.startswith("/"):
        raise UnsafePathError("Absolute paths are not allowed.")
    path = PurePosixPath(raw)
    parts = raw.split("/")
    if len(parts) > MAX_PATH_DEPTH:
        raise UnsafePathError("Artifact path is too deep.")
    for part in parts:
        if part in {"", ".", ".."}:
            raise UnsafePathError("Artifact path must not contain empty, '.' or '..' components.")
        if part.startswith("."):
            raise UnsafePathError("Hidden files are not served.")
        if part.endswith((" ", ".")) or _WINDOWS_RESERVED.match(part):
            raise UnsafePathError("Artifact path contains an invalid component.")
    return path


def resolve_within(root: Path, relative: PurePosixPath) -> Path:
    """Resolve ``root/relative`` and guarantee it stays inside ``root``.

    Every existing component is checked with ``lstat`` so that a symbolic link
    (or Windows junction) anywhere on the path is rejected, even one pointing
    back inside the root. Raises :class:`FileNotFoundError` if the target does
    not exist.
    """
    root_resolved = root.resolve(strict=True)
    current = root_resolved
    for part in relative.parts:
        current = current / part
        if not os.path.lexists(current):
            raise FileNotFoundError(part)
        if current.is_symlink() or _is_junction(current):
            raise UnsafePathError("Symbolic links are not followed.")
    resolved = current.resolve(strict=True)
    if not resolved.is_relative_to(root_resolved):
        raise UnsafePathError("Path escapes the run directory.")
    return resolved


def _is_junction(path: Path) -> bool:
    is_junction = getattr(os.path, "isjunction", None)  # Python 3.12+
    return bool(is_junction and is_junction(path))


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------
_REDACTED = "[REDACTED]"
_SECRET_KEY_NAMES = re.compile(r"(token|secret|password|passwd|api[_-]?key|private[_-]?key|authorization|credential)", re.IGNORECASE)
_TEXT_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"([?&](?:token|access_token|api_key|key)=)[^&\s\"']+", re.IGNORECASE), r"\1" + _REDACTED),
    (re.compile(r"(Authorization:\s*(?:Bearer|token)\s+)\S+", re.IGNORECASE), r"\1" + _REDACTED),
    (re.compile(r"\b(?:Bearer|token)\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE), _REDACTED),
    (re.compile(r"(PrivateKey\s*=\s*)\S+", re.IGNORECASE), r"\1" + _REDACTED),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.DOTALL), _REDACTED),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}\b"), _REDACTED),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), _REDACTED),
    (re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?/\S*\?token=\S+"), _REDACTED),
    (re.compile(r"((?:COMPACTAI_)?[A-Z_]*(?:TOKEN|SECRET|API_KEY|PASSWORD)\s*[=:]\s*)\S+"), r"\1" + _REDACTED),
    (re.compile(r"\b((?:access_|api_|auth_|jupyter_)?(?:token|secret|password|passwd|api_key)\s*[=:]\s*)(?!\[REDACTED\])[^\s&\"',;]+", re.IGNORECASE),
     r"\1" + _REDACTED),
]


def redact_text(text: str) -> str:
    """Mask tokens, keys and secret URLs in free text (logs, tool traces)."""
    for pattern, replacement in _TEXT_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_obj(value: Any, *, _depth: int = 0) -> Any:
    """Recursively redact secrets in JSON-like data. Keys that name a secret are masked entirely."""
    if _depth > 12:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _SECRET_KEY_NAMES.search(key_text) and not isinstance(item, (dict, list)):
                out[key_text] = _REDACTED
            else:
                out[key_text] = redact_obj(item, _depth=_depth + 1)
        return out
    if isinstance(value, list):
        return [redact_obj(item, _depth=_depth + 1) for item in value[:1000]]
    if isinstance(value, str):
        return redact_text(value)
    return value

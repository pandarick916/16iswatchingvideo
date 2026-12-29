"""Portable metadata: local paths and credentials do not belong in shared JSON."""

from __future__ import annotations

import re
from pathlib import Path

from providers.safety import sanitize_url

_AUTH = re.compile(r"(?i)\bauthorization\s*:\s*(?:bearer\s+)?[^\s,;]+")
_BEARER = re.compile(r"(?i)\bbearer\s+[^\s,;]+")
_CREDENTIAL = re.compile(
    r"(?i)\b(api[_-]?key|access[_-]?token|refresh[_-]?token|hy_user|hy_token|token|cookie|secret)"
    r"\b\s*([:=])\s*[^\s,;]+"
)
_LINK = re.compile(r"https?://[^\s<>'\"]+", re.IGNORECASE)


def portable_path(value: str, artifact_root: Path) -> str:
    path = Path(value).expanduser()
    if not path.is_absolute():
        return path.as_posix()
    try:
        return path.resolve().relative_to(Path(artifact_root).resolve()).as_posix()
    except (OSError, ValueError):
        return path.name


def redact_error_text(value: str) -> str:
    text = _AUTH.sub("Authorization: [REDACTED]", str(value))
    text = _BEARER.sub("Bearer [REDACTED]", text)
    text = _CREDENTIAL.sub(lambda match: f"{match.group(1)}=[REDACTED]", text)

    def clean_link(match: re.Match[str]) -> str:
        trailing = ""
        token = match.group(0)
        while token and token[-1] in ".,);]":
            trailing = token[-1] + trailing
            token = token[:-1]
        return (sanitize_url(token) or "[REDACTED-URL]") + trailing

    return _LINK.sub(clean_link, text)[:1000]


def sanitize_metadata_tree(value, *, artifact_root: Path, key: str = ""):
    if isinstance(value, dict):
        return {
            child_key: sanitize_metadata_tree(child, artifact_root=artifact_root, key=child_key)
            for child_key, child in value.items()
            if child_key != "raw_ytdlp_metadata"
        }
    if isinstance(value, list):
        return [sanitize_metadata_tree(item, artifact_root=artifact_root, key=key) for item in value]
    if isinstance(value, str):
        if key == "error" or key.endswith("_error"):
            return redact_error_text(value)
        if key == "path" or key.endswith("_path"):
            return portable_path(value, artifact_root)
        if key in {"url", "uri"} or key.endswith(("_url", "_uri")):
            return sanitize_url(value)
    return value

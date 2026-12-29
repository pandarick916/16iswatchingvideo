"""Helpers for writing safe, portable provider records."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


def sanitize_url(value: object) -> str | None:
    """Keep only scheme, host, port and path from an http(s) URL."""
    if not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    try:
        parts = urlsplit(raw)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.lower() not in {"http", "https"} or not host:
        return None
    host_text = f"[{host}]" if ":" in host else host
    netloc = f"{host_text}:{port}" if port is not None else host_text
    return urlunsplit((parts.scheme.lower(), netloc, parts.path or "", "", ""))


def artifact_basename(value: str | Path | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1] or None

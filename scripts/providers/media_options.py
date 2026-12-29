"""Shared download-quality policy for yt-dlp providers."""

from __future__ import annotations

from pathlib import Path

_HEIGHTS = {"480p": 480, "720p": 720, "1080p": 1080}


def format_selector(quality: str = "1080p") -> str:
    if quality == "best":
        return "bv*+ba/b"
    height = _HEIGHTS.get(quality)
    if height is None:
        raise ValueError("Download quality must be 480p, 720p, 1080p or best.")
    return f"bv*[height={height}]+ba/b[height={height}]/bv*+ba/b"


def quality_filename(filename: str, quality: str) -> str:
    path = Path(filename)
    return f"{path.stem}-{quality}{path.suffix}"

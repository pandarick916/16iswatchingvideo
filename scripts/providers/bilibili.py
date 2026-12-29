"""Bilibili source route backed by the shared yt-dlp engine."""

from __future__ import annotations

from urllib.parse import urlparse

from . import generic

PLATFORM = "bilibili"


def supports(url: str) -> bool:
    host = urlparse(url).netloc.lower().split(":")[0]
    return host == "b23.tv" or host == "bilibili.com" or host.endswith(".bilibili.com")


def fetch(url: str, output_root, *, metadata_only: bool = False, **options):
    return generic.fetch(url, output_root, metadata_only=metadata_only, **options)

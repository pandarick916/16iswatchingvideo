"""Douyin source route backed by the shared yt-dlp engine."""

from __future__ import annotations

from urllib.parse import urlparse

from . import generic

PLATFORM = "douyin"


def supports(url: str) -> bool:
    host = urlparse(url).netloc.lower().split(":")[0]
    if host == "v.douyin.com" or host == "iesdouyin.com":
        return True
    return host == "douyin.com" or host.endswith(".douyin.com")


def fetch(url: str, output_root, *, metadata_only: bool = False, **options):
    return generic.fetch(url, output_root, metadata_only=metadata_only, **options)

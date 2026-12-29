"""Provider registry and source routing."""

from __future__ import annotations

from urllib.parse import urlparse

from . import bilibili, douyin, generic, local_file, xiaohongshu, youtube

PROVIDERS = (douyin, bilibili, youtube, xiaohongshu, generic)


def detect_provider(url: str):
    for provider in PROVIDERS:
        try:
            if provider.supports(url):
                return provider
        except ValueError:
            continue
    return None


def detect_local_provider(source: str):
    return local_file if local_file.supports(source) else None


def planned_provider_for(url: str) -> str | None:
    return None

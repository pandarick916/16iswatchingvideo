"""Fallback provider for any HTTP(S) page yt-dlp can extract."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from time import strftime
from urllib.parse import urlparse

from subtitles import fetch_platform_subtitles
from .media_options import format_selector, quality_filename
from .safety import artifact_basename, sanitize_url


PLATFORM = "generic"


def supports(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    return parsed.scheme.lower() in {"http", "https"} and bool(parsed.hostname)


def fetch(url: str, output_root: Path, *, metadata_only: bool = False, **options) -> dict:
    metadata = _extract_metadata(url)
    platform = _safe_id(str(metadata.get("extractor_key") or metadata.get("extractor") or "generic")).lower()
    item_id = _item_id(metadata)
    folder = output_root / f"{platform}-{item_id}"
    folder.mkdir(parents=True, exist_ok=True)

    caption = _post_caption(metadata)
    post_caption_path = folder / "post_caption.txt"
    post_caption_path.write_text(caption, encoding="utf-8")
    video_path = None
    subtitle_result = {"status": "skipped"}
    if not metadata_only:
        if options.get("prefer_subtitles", True):
            subtitle_result = fetch_platform_subtitles(
                metadata, folder, language=options.get("asr_language", "auto")
            )
        quality = options.get("download_quality", "1080p")
        video_path = _download_video(
            url,
            folder,
            quality_filename(_safe_filename(metadata.get("title"), item_id), quality),
            quality=quality,
        )
    normalized = _normalize_metadata(
        url,
        metadata,
        platform=platform,
        item_id=item_id,
        caption=caption,
        video_path=video_path,
        metadata_only=metadata_only,
    )
    metadata_path = folder / "metadata.json"
    metadata_path.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "platform": platform,
        "platform_subtitles": subtitle_result,
        "id": item_id,
        "output_dir": str(folder),
        "video_path": str(video_path) if video_path else None,
        "post_caption_path": str(post_caption_path),
        "caption_path": str(post_caption_path),
        "metadata_path": str(metadata_path),
        "post_caption": caption,
        "caption": caption,
        "author": normalized.get("author", {}).get("nickname"),
        "duration_seconds": normalized.get("video", {}).get("duration_seconds"),
        "resolution": normalized.get("video", {}).get("resolution"),
        "download_method": normalized.get("download", {}).get("method"),
    }


def _extract_metadata(url: str) -> dict:
    commands = [
        _base_command() + ["--skip-download", "--write-subs", "--write-auto-subs", "--dump-single-json", url],
        _base_command() + ["--cookies-from-browser", "chrome", "--skip-download", "--write-subs", "--write-auto-subs", "--dump-single-json", url],
    ]
    return json.loads(_run_first_successful(commands))


def _download_video(url: str, folder: Path, filename: str, *, quality: str = "1080p") -> Path:
    output_path = folder / filename
    commands = [
        _base_command() + ["-f", format_selector(quality), "--merge-output-format", "mp4", "-o", str(output_path), url],
        _base_command()
        + ["--cookies-from-browser", "chrome", "-f", format_selector(quality), "--merge-output-format", "mp4", "-o", str(output_path), url],
    ]
    _run_first_successful(commands, timeout=1200)
    if output_path.exists():
        return output_path
    matches = sorted(
        path
        for path in folder.glob(f"{output_path.stem}.*")
        if path.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}
    )
    if matches:
        return matches[0]
    raise RuntimeError("yt-dlp reported success but no downloaded video file was found.")


def _base_command() -> list[str]:
    return [
        _require_ytdlp(),
        "--no-playlist",
        "--retries",
        "10",
        "--fragment-retries",
        "10",
        "--socket-timeout",
        "30",
        "--extractor-retries",
        "3",
    ]


def _normalize_metadata(
    source_url: str,
    metadata: dict,
    *,
    platform: str,
    item_id: str,
    caption: str,
    video_path: Path | None,
    metadata_only: bool,
) -> dict:
    width = metadata.get("width")
    height = metadata.get("height")
    return {
        "platform": platform,
        "extractor": metadata.get("extractor"),
        "extractor_key": metadata.get("extractor_key"),
        "source_url": sanitize_url(source_url),
        "final_url": sanitize_url(metadata.get("webpage_url") or metadata.get("original_url")),
        "fetched_at": strftime("%Y-%m-%dT%H:%M:%S%z"),
        "id": item_id,
        "caption": caption,
        "title": metadata.get("title"),
        "description": metadata.get("description"),
        "tags": metadata.get("tags") or [],
        "categories": metadata.get("categories") or [],
        "author": {
            "nickname": metadata.get("uploader") or metadata.get("channel"),
            "id": metadata.get("uploader_id") or metadata.get("channel_id"),
            "url": sanitize_url(metadata.get("uploader_url") or metadata.get("channel_url")),
        },
        "video": {
            "width": width,
            "height": height,
            "resolution": _resolution(width, height),
            "duration_seconds": metadata.get("duration"),
            "view_count": metadata.get("view_count"),
            "like_count": metadata.get("like_count"),
            "comment_count": metadata.get("comment_count"),
        },
        "download": {
            "method": "yt_dlp_generic",
            "video_path": artifact_basename(video_path),
            "metadata_only": metadata_only,
        },
    }


def _post_caption(metadata: dict) -> str:
    parts = []
    title = (metadata.get("title") or "").strip()
    description = (metadata.get("description") or "").strip()
    if title:
        parts.append(title)
    if description and description != title:
        parts.append(description)
    return "\n\n".join(parts)


def _item_id(metadata: dict) -> str:
    for key in ("id", "display_id", "webpage_url_basename"):
        value = metadata.get(key)
        if value:
            return _safe_id(str(value))
    return "unknown"


def _safe_id(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", value).strip("-") or "unknown"


def _safe_filename(title: str | None, item_id: str) -> str:
    stem = title or item_id
    stem = re.sub(r"[\\/:*?\"<>|\n\r\t]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    stem = stem[:80].strip() or item_id
    return f"{stem}-{item_id}.mp4"


def _resolution(width, height) -> str | None:
    return f"{width}x{height}" if width and height else None


def _run_first_successful(commands: list[list[str]], *, timeout: int = 240) -> str:
    errors = []
    for command in commands:
        try:
            completed = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            errors.append(f"timed out after {timeout}s")
            continue
        if completed.returncode == 0:
            return completed.stdout
        errors.append(completed.stderr.strip() or completed.stdout.strip())
    raise RuntimeError("yt-dlp generic route failed: " + " | ".join(errors))


def _require_ytdlp() -> str:
    yt_dlp = shutil.which("yt-dlp")
    if yt_dlp:
        return yt_dlp
    raise RuntimeError("generic provider requires yt-dlp, but yt-dlp is not installed or not on PATH.")

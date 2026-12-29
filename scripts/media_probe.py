"""Minimal ffprobe adapter used to validate video files."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


def _number(value):
    try:
        return round(float(value), 3)
    except (TypeError, ValueError):
        return None


def _integer(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def probe_video(path: Path) -> dict:
    media = Path(path)
    if not media.is_file():
        raise RuntimeError(f"Video file does not exist: {media}")
    if media.stat().st_size <= 0:
        raise RuntimeError(f"Video file is empty: {media}")
    executable = shutil.which("ffprobe")
    if executable is None:
        raise RuntimeError("ffprobe is required for media validation but was not found on PATH.")
    fingerprint = ["-v", "error", "-show_entries",
                   "format=duration,size,format_name:stream=codec_type,codec_name,width,height,r_frame_rate",
                   "-of", "json", str(media)]
    try:
        finished = subprocess.run(
            [executable, *fingerprint], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60, check=False,
        )
    except subprocess.TimeoutExpired as missing:
        raise RuntimeError("ffprobe media validation timed out after 60 seconds.") from missing
    if finished.returncode != 0:
        detail = (finished.stderr or finished.stdout or "").strip()
        raise RuntimeError(f"Downloaded file is not a valid readable video: {detail}")
    try:
        probe = json.loads(finished.stdout)
    except json.JSONDecodeError as broken:
        raise RuntimeError("ffprobe returned invalid JSON.") from broken
    streams = probe.get("streams") or []
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), None)
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    if video is None:
        raise RuntimeError("Downloaded media does not contain a video stream.")
    container = probe.get("format") or {}
    width = _integer(video.get("width"))
    height = _integer(video.get("height"))
    return {
        "duration_seconds": _number(container.get("duration")),
        "width": width,
        "height": height,
        "resolution": f"{width}x{height}" if width and height else None,
        "video_codec": video.get("codec_name"),
        "has_audio": audio is not None,
        "audio_codec": audio.get("codec_name") if audio else None,
        "frame_rate": video.get("r_frame_rate"),
        "format_name": container.get("format_name"),
        "size_bytes": media.stat().st_size,
    }

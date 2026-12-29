"""Local media provider: no copy, no upload, stable artifact folder."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from time import strftime

from media_probe import probe_video
from .safety import artifact_basename

PLATFORM = "local_file"
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}


def supports(source: str) -> bool:
    path = Path(source).expanduser()
    return path.is_file() and path.suffix.lower() in VIDEO_SUFFIXES


def fetch(source: str, output_root: Path, *, metadata_only: bool = False, **options) -> dict:
    path = Path(source).expanduser().resolve()
    if not supports(str(path)):
        raise RuntimeError(f"Unsupported or missing local video file: {path}")
    signature = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:10]
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", path.stem).strip("-") or "video"
    folder = Path(output_root) / f"local-{stem[:60]}-{signature}"
    folder.mkdir(parents=True, exist_ok=True)
    media_info = probe_video(path)
    caption = str(options.get("local_caption") or "").strip()
    caption_path = folder / "post_caption.txt"
    caption_path.write_text(caption + ("\n" if caption else ""), encoding="utf-8")
    record = {
        "platform": PLATFORM,
        "source_path": artifact_basename(path),
        "fetched_at": strftime("%Y-%m-%dT%H:%M:%S%z"),
        "id": f"{stem}-{signature}",
        "caption": caption,
        "video": media_info,
        "download": {"method": "local_file", "metadata_only": metadata_only},
    }
    metadata_path = folder / "metadata.json"
    metadata_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "platform": PLATFORM,
        "id": record["id"],
        "output_dir": str(folder),
        "video_path": None if metadata_only else str(path),
        "post_caption_path": str(caption_path),
        "caption_path": str(caption_path),
        "metadata_path": str(metadata_path),
        "post_caption": caption,
        "caption": caption,
        "author": options.get("local_author"),
        "duration_seconds": media_info.get("duration_seconds"),
        "resolution": media_info.get("resolution"),
        "download_method": "local_file",
    }

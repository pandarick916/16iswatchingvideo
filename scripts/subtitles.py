"""Normalize timed captions from subtitle files and extractor metadata."""

from __future__ import annotations

import html
import json
import math
import re
from pathlib import Path
from urllib.request import Request, urlopen

_TAG = re.compile(r"<[^>]+>")
_BLOCK_SPLIT = re.compile(r"\n\s*\n")


def _clock_to_seconds(text: str) -> float:
    clean = text.strip().replace(",", ".")
    pieces = clean.split(":")
    values = [float(piece) for piece in pieces]
    total = 0.0
    for value in values:
        total = total * 60.0 + value
    return total


def normalize_timed_text(content: str) -> list[dict]:
    """Read SRT or WebVTT text into start/end seconds plus plain text."""
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    cues: list[dict] = []
    for block in _BLOCK_SPLIT.split(normalized):
        rows = block.splitlines()
        for index, row in enumerate(rows):
            if "-->" not in row:
                continue
            left, right = row.split("-->", 1)
            start = left.strip()
            end = right.strip().split()[0] if right.strip() else ""
            try:
                begin = _clock_to_seconds(start)
                finish = _clock_to_seconds(end)
            except (ValueError, IndexError):
                break
            body = html.unescape(_TAG.sub("", " ".join(rows[index + 1:]))).strip()
            if body and 0 <= begin < finish and math.isfinite(begin) and math.isfinite(finish):
                cues.append({"start": begin, "end": finish, "text": body})
            break
    return sorted(cues, key=lambda cue: (cue["start"], cue["end"]))


def _ass_seconds(text: str) -> float:
    hours, minutes, seconds = text.strip().split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def normalize_ass(content: str) -> list[dict]:
    cues: list[dict] = []
    events = False
    for raw in content.splitlines():
        line = raw.strip()
        if line.startswith("["):
            events = line.lower() == "[events]"
            continue
        if not events or not line.lower().startswith("dialogue:"):
            continue
        fields = line.split(":", 1)[1].split(",", 9)
        if len(fields) < 10:
            continue
        try:
            begin = _ass_seconds(fields[1])
            finish = _ass_seconds(fields[2])
        except ValueError:
            continue
        body = re.sub(r"\{[^}]*\}", "", fields[9])
        body = body.replace("\\N", " ").replace("\\n", " ").replace("\\h", " ").strip()
        if body and 0 <= begin < finish and math.isfinite(begin) and math.isfinite(finish):
            cues.append({"start": begin, "end": finish, "text": body})
    return sorted(cues, key=lambda cue: (cue["start"], cue["end"]))


def normalize_captions(payload: dict) -> list[dict]:
    if not isinstance(payload, dict):
        return []
    items = payload.get("events", payload.get("body", []))
    cues: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            if "tStartMs" in item:
                begin = float(item["tStartMs"]) / 1000.0
                finish = begin + float(item.get("dDurationMs", 0)) / 1000.0
                body = "".join(str(part.get("utf8", "")) for part in item.get("segs", []))
            else:
                begin = float(item["from"])
                finish = float(item["to"])
                body = str(item.get("content", ""))
            body = body.strip()
            if body and 0 <= begin < finish and math.isfinite(begin) and math.isfinite(finish):
                cues.append({"start": begin, "end": finish, "text": body})
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(cues, key=lambda cue: (cue["start"], cue["end"]))


def import_subtitle_file(path: Path, output_dir: Path) -> dict:
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise RuntimeError(f"Subtitle file does not exist: {source}")
    suffix = source.suffix.lower()
    content = source.read_text(encoding="utf-8-sig")
    if suffix in {".srt", ".vtt"}:
        cues = normalize_timed_text(content)
    elif suffix == ".ass":
        cues = normalize_ass(content)
    else:
        raise RuntimeError("Subtitle file must be .srt, .vtt, or .ass.")
    if not cues:
        raise RuntimeError("Subtitle file contains no usable timed text.")
    destination = Path(output_dir) / "local_subtitles.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(
            {"status": "done", "backend": "local-subtitle-file", "language": "user-supplied", "segments": cues},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "status": "done",
        "backend": "local-subtitle-file",
        "path": str(destination),
        "segment_count": len(cues),
        "label": source.name,
    }


def _language_code(language: str) -> str:
    lowered = (language or "auto").strip().lower()
    return {"chinese": "zh", "mandarin": "zh", "english": "en", "auto": "auto"}.get(lowered, lowered)


def _language_matches(track_language: str, requested: str) -> bool:
    candidate = track_language.lower().removeprefix("ai-")
    if requested == "auto":
        return True
    if requested == "zh":
        return candidate.startswith(("zh", "cmn"))
    return candidate.startswith(requested)


def _load_track(entry: dict, headers: dict) -> list[dict]:
    suffix = str(entry.get("ext") or "").lower()
    raw = entry.get("data")
    if raw is None:
        url = entry.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            return []
        request = Request(url, headers={**headers, **(entry.get("http_headers") or {})})
        with urlopen(request, timeout=20) as response:
            raw = response.read().decode("utf-8-sig")
    if suffix in {"srt", "vtt"}:
        return normalize_timed_text(str(raw))
    payload = raw if isinstance(raw, dict) else json.loads(str(raw))
    return normalize_captions(payload)


def fetch_platform_subtitles(metadata: dict, output_dir: Path, *, language: str = "zh") -> dict:
    """Fetch the best usable caption track from extractor metadata."""
    wanted = _language_code(language)
    candidates: list[tuple[int, str, str, dict]] = []
    groups = (
        ("platform-subtitles", metadata.get("subtitles") or {}),
        ("platform-auto-captions", metadata.get("automatic_captions") or {}),
    )
    for source_name, tracks in groups:
        if not isinstance(tracks, dict):
            continue
        for track_language, entries in tracks.items():
            if not _language_matches(str(track_language), wanted):
                continue
            for entry in entries or []:
                if not isinstance(entry, dict):
                    continue
                suffix = str(entry.get("ext") or "").lower()
                if suffix not in {"srt", "vtt", "json", "json3"}:
                    continue
                if not entry.get("data") and not str(entry.get("url") or "").startswith("https://"):
                    continue
                backend = "platform-auto-captions" if str(track_language).lower().startswith("ai-") or source_name == "platform-auto-captions" else "platform-subtitles"
                candidates.append((1 if backend == "platform-auto-captions" else 0, backend, str(track_language), entry))
                break
    candidates.sort(key=lambda item: item[0])
    destination = Path(output_dir) / "platform_subtitles.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    headers = metadata.get("http_headers") or {}
    for _, backend, track_language, entry in candidates:
        try:
            cues = _load_track(entry, headers)
        except (OSError, ValueError, TypeError, KeyError):
            continue
        if not cues:
            continue
        payload = {"status": "done", "backend": backend, "language": track_language, "segments": cues}
        destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"status": "done", "backend": backend, "path": str(destination), "segment_count": len(cues)}
    return {"status": "unavailable", "error": "No usable caption track; continue to audio ASR."}


def use_platform_subtitles(path: Path, output_dir: Path) -> dict:
    from asr import _write_normalized_segments

    source = Path(path)
    payload = json.loads(source.read_text(encoding="utf-8"))
    cues = payload.get("segments") or []
    if not cues:
        raise RuntimeError("Platform captions contain no timed text.")
    folder = Path(output_dir)
    transcript = folder / "transcript.txt"
    segments = folder / "transcript.segments.jsonl"
    transcript.write_text("\n".join(str(cue["text"]) for cue in cues) + "\n", encoding="utf-8")
    _write_normalized_segments(source, transcript, segments, payload["backend"])
    return {
        "status": "done",
        "backend": payload["backend"],
        "transcript_path": str(transcript),
        "segments_path": str(segments),
        "raw_json_path": str(source),
        "reused": True,
        "timestamp_precision": "platform-caption",
        "warnings": ["Automatic platform captions may contain recognition errors."]
        if payload["backend"] == "platform-auto-captions"
        else [],
    }

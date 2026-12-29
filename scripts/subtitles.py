"""Recover real timed captions; never assign guessed word timestamps."""
from __future__ import annotations

import json
import html
import math
import re
from pathlib import Path
from urllib.request import Request, urlopen


def fetch_platform_subtitles(metadata: dict, output_dir: Path, *, language: str = 'zh') -> dict:
    """Prefer human-labelled tracks, then automatic captions. Failure is nonfatal."""
    candidates = []
    requested = language.lower()
    requested = {'chinese': 'zh', 'mandarin': 'zh', 'english': 'en'}.get(requested, requested)
    for kind, field in (('platform-subtitles', 'subtitles'), ('platform-auto-captions', 'automatic_captions')):
        for lang, entries in (metadata.get(field) or {}).items():
            # Do not silently substitute an unrelated language when Chinese was requested.
            normalized_lang = lang.lower().removeprefix('ai-')
            if requested != 'auto' and not (normalized_lang.startswith(('zh', 'cmn')) if requested == 'zh' else normalized_lang.startswith(requested)):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                if entry.get('ext') in ('json', 'json3', 'srt', 'vtt') and (entry.get('data') or entry.get('url', '').startswith('https://')):
                    actual_kind = 'platform-auto-captions' if lang.startswith('ai-') else kind
                    candidates.append((actual_kind, lang, entry))
    candidates.sort(key=lambda c: c[0] == 'platform-auto-captions')
    destination = output_dir / 'platform_subtitles.json'
    for kind, lang, entry in candidates:
        try:
            headers = {**(metadata.get('http_headers') or {}), **(entry.get('http_headers') or {})}
            content = entry.get('data')
            if content is None:
                with urlopen(Request(entry['url'], headers=headers), timeout=20) as response:
                    content = response.read().decode('utf-8-sig')
            records = normalize_timed_text(content) if entry['ext'] in ('srt', 'vtt') else normalize_captions(json.loads(content))
            if not records:
                continue
            result = {'status': 'done', 'backend': kind, 'language': lang, 'segments': records}
            destination.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
            return {'status': 'done', 'backend': kind, 'path': str(destination), 'segment_count': len(records)}
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return {'status': 'unavailable', 'error': 'No usable caption track; continue to audio ASR.'}


def normalize_timed_text(content: str) -> list[dict]:
    def seconds(stamp):
        parts = stamp.replace(',', '.').split(':')
        return sum(float(value) * (60 ** i) for i, value in enumerate(reversed(parts)))
    records = []
    for block in re.split(r'\n\s*\n', content.replace('\r\n', '\n')):
        lines = block.splitlines()
        for i, line in enumerate(lines):
            match = re.match(r'([\d:.,]+)\s+-->\s+([\d:.,]+)', line)
            if match:
                text = html.unescape(re.sub('<[^>]+>', '', ' '.join(lines[i+1:]))).strip()
                start, end = map(seconds, match.groups())
                if text and 0 <= start < end:
                    records.append({'start': start, 'end': end, 'text': text})
                break
    return records


def normalize_captions(payload: dict) -> list[dict]:
    records = []
    if not isinstance(payload, dict):
        return records
    for item in payload.get('body', payload.get('events', [])):
        if not isinstance(item, dict):
            continue
        try:
            if 'from' in item:
                start, end = float(item['from']), float(item['to'])
                text = str(item.get('content') or '').strip()
            else:
                start = float(item['tStartMs']) / 1000
                end = start + float(item['dDurationMs']) / 1000
                text = ''.join(str(s.get('utf8') or '') for s in item.get('segs', [])).strip()
            if text and math.isfinite(start) and math.isfinite(end) and 0 <= start < end:
                records.append({'start': start, 'end': end, 'text': text})
        except (KeyError, TypeError, ValueError):
            continue
    return sorted(records, key=lambda r: (r['start'], r['end']))


def import_subtitle_file(path: Path, output_dir: Path) -> dict:
    """Use a user-supplied SRT/VTT/ASS file as the timed transcript track."""
    path = path.expanduser().resolve()
    if not path.is_file():
        raise RuntimeError(f"Subtitle file does not exist: {path}")
    suffix = path.suffix.lower()
    content = path.read_text(encoding="utf-8-sig")
    if suffix in {".srt", ".vtt"}:
        records = normalize_timed_text(content)
    elif suffix == ".ass":
        records = normalize_ass(content)
    else:
        raise RuntimeError("Subtitle file must be .srt, .vtt, or .ass.")
    if not records:
        raise RuntimeError("Subtitle file contains no usable timed text.")
    destination = output_dir / "local_subtitles.json"
    destination.write_text(
        json.dumps(
            {
                "status": "done",
                "backend": "local-subtitle-file",
                "language": "user-supplied",
                "segments": records,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return {
        "status": "done",
        "backend": "local-subtitle-file",
        "path": str(destination),
        "segment_count": len(records),
        "label": path.name,
    }


def normalize_ass(content: str) -> list[dict]:
    records = []
    in_events = False
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_events = stripped.lower() == "[events]"
            continue
        if not in_events or not stripped.lower().startswith("dialogue:"):
            continue
        fields = stripped.split(":", 1)[1].split(",", 9)
        if len(fields) < 10:
            continue
        try:
            start = _ass_seconds(fields[1])
            end = _ass_seconds(fields[2])
        except ValueError:
            continue
        text = re.sub(r"\{[^}]*\}", "", fields[9])
        text = text.replace("\\N", " ").replace("\\n", " ").replace("\\h", " ").strip()
        if text and 0 <= start < end and math.isfinite(start) and math.isfinite(end):
            records.append({"start": start, "end": end, "text": text})
    return sorted(records, key=lambda r: (r['start'], r['end']))


def _ass_seconds(stamp: str) -> float:
    hours, minutes, seconds = stamp.strip().split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def use_platform_subtitles(path: Path, output_dir: Path) -> dict:
    from asr import _write_normalized_segments
    payload = json.loads(path.read_text(encoding='utf-8'))
    records = payload.get('segments') or []
    if not records:
        raise RuntimeError('Platform captions contain no timed text.')
    transcript = output_dir / 'transcript.txt'
    transcript.write_text('\n'.join(r['text'] for r in records) + '\n', encoding='utf-8')
    segments = output_dir / 'transcript.segments.jsonl'
    _write_normalized_segments(path, transcript, segments, payload['backend'])
    return {'status': 'done', 'backend': payload['backend'], 'transcript_path': str(transcript),
            'segments_path': str(segments), 'raw_json_path': str(path), 'reused': True,
            'timestamp_precision': 'platform-caption',
            'warnings': ['Automatic platform captions may contain recognition errors.'] if payload['backend'] == 'platform-auto-captions' else []}

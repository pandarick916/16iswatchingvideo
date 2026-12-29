"""Render local speech and keyframe evidence into one Markdown handoff."""

from __future__ import annotations

import json
from pathlib import Path


def _clock(value_ms: int) -> str:
    total = max(0, int(value_ms))
    seconds, millis = divmod(total, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def _duration(value) -> str:
    try:
        return _clock(int(round(float(value) * 1000)))
    except (TypeError, ValueError):
        return "未知"


def _text(value) -> str:
    if not value:
        return ""
    try:
        return Path(value).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _jsonl(value) -> list[dict]:
    if not value:
        return []
    try:
        rows = Path(value).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    items = []
    for row in rows:
        try:
            item = json.loads(row)
        except ValueError:
            continue
        if isinstance(item, dict):
            items.append(item)
    return items


def _display_path(value, folder: Path) -> str:
    if not value:
        return "（未记录）"
    path = Path(str(value))
    if path.is_absolute():
        try:
            return path.resolve().relative_to(Path(folder).resolve()).as_posix()
        except (ValueError, OSError):
            return path.name
    return str(value)


def render_multimodal_transcript(result: dict, output_dir: Path, *, asr_result: dict | None = None,
                                 frames_result: dict | None = None) -> Path:
    folder = Path(output_dir)
    destination = folder / "multimodal_transcript.md"
    caption = _text(result.get("post_caption_path"))
    transcript = _text((asr_result or {}).get("transcript_path"))
    segments = _jsonl((asr_result or {}).get("segments_path"))
    frames = _jsonl((frames_result or {}).get("frames_path"))
    title = caption.splitlines()[0].strip() if caption else result.get("id") or "视频资料"
    lines = [
        f"# {title}", "", "## 基本信息", "",
        f"- 平台：{result.get('platform') or 'unknown'}",
        f"- 作者：{result.get('author') or '未知'}",
        f"- 视频 ID：{result.get('id') or '未知'}",
        f"- 时长：{_duration(result.get('duration_seconds'))}",
        f"- 分辨率：{result.get('resolution') or '未知'}",
        f"- ASR 状态：{(asr_result or {}).get('status', '未运行')}",
        f"- 语音/字幕来源：{(asr_result or {}).get('backend', '未运行')}",
        f"- 关键帧状态：{(frames_result or {}).get('status', '未运行')}",
        f"- 关键帧数量：{(frames_result or {}).get('frame_count', len(frames))}",
        "",
    ]
    if caption:
        lines += ["## 平台原文案", "", caption, ""]
    lines += ["## 口播/对白", "", transcript or "（没有可用的音频转写。）", ""]
    lines += ["## 关键帧", ""]
    if frames:
        for frame in frames:
            timestamp = int(frame.get("timestamp_ms") or 0)
            quality = frame.get("quality") or {}
            score = quality.get("score") if isinstance(quality, dict) else None
            reason = frame.get("sampling_reason") or "未注明"
            path_text = _display_path(frame.get("path"), folder)
            quality_text = f"，质量分 {float(score):.3f}" if isinstance(score, (int, float)) else ""
            lines.append(f"- {_clock(timestamp)} · {reason} · `{path_text}`{quality_text}")
    elif (frames_result or {}).get("status") == "failed":
        lines.append(f"（关键帧提取失败：{(frames_result or {}).get('error') or '未知原因'}）")
    else:
        lines.append("（本次未提取关键帧。）")
    issues = []
    if (asr_result or {}).get("error"):
        issues.append(f"ASR：{asr_result['error']}")
    for warning in (asr_result or {}).get("warnings") or []:
        issues.append(f"语音/字幕：{warning}")
    if (frames_result or {}).get("error"):
        issues.append(f"关键帧：{frames_result['error']}")
    if any(segment.get("timestamp_precision") == "chunk" for segment in segments):
        issues.append("语音时间精度：部分 ASR 仅为音频块级定位，不是词句级精确对齐。")
    if issues:
        lines += ["", "## 信息缺口", ""]
        lines += [f"- {item}" for item in issues]
    lines += [
        "", "## 证据与使用说明", "",
        "- 口播与对白来自本地字幕或本地 ASR；关键帧是本地从原视频抽取的图像证据。",
        "- 关键帧只是采样点，不等同于逐帧理解；帧与帧之间的动作、转场和文字可能缺失。",
        "- 结构化记录（`transcript.segments.jsonl`、`frames.jsonl`）用于追溯；该 Markdown 可直接作为下游文本输入。",
        "",
    ]
    destination.write_text("\n".join(lines), encoding="utf-8")
    return destination

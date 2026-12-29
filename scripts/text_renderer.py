"""Assemble a timestamped, human-readable multimodal transcript."""

from __future__ import annotations

import json
from pathlib import Path


def _clock(value_ms: int) -> str:
    total_ms = max(0, int(value_ms))
    seconds, milliseconds = divmod(total_ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def _duration(value) -> str:
    try:
        return _clock(int(round(float(value) * 1000)))
    except (TypeError, ValueError):
        return "未知"


def _read_text(value) -> str:
    if not value:
        return ""
    try:
        return Path(value).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _read_jsonl(value) -> list[dict]:
    if not value:
        return []
    try:
        rows = Path(value).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    result = []
    for row in rows:
        try:
            item = json.loads(row)
        except ValueError:
            continue
        if isinstance(item, dict):
            result.append(item)
    return result


def _read_json(value) -> dict:
    if not value:
        return {}
    try:
        item = json.loads(Path(value).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return item if isinstance(item, dict) else {}


def _nearby_speech(timestamp_ms: int, segments: list[dict], *, end_ms: int | None = None) -> str | None:
    interval = end_ms is not None and end_ms > timestamp_ms
    matches = []
    for segment in segments:
        start, end = segment.get("start_ms"), segment.get("end_ms")
        if not isinstance(start, int) or not isinstance(end, int) or end <= start:
            continue
        if interval:
            overlaps = start < end_ms and end > timestamp_ms
        else:
            overlaps = start - 1000 <= timestamp_ms <= end + 1000
        if overlaps:
            text = str(segment.get("text") or "").strip()
            if text:
                matches.append((start, text))
                if not interval:
                    break
    if not matches:
        return None
    return "\n\n".join(text for _, text in sorted(matches, key=lambda item: item[0]))


def _render_note(note: dict, output_dir: Path, segments: list[dict]) -> list[str]:
    start_ms = int(note.get("timestamp_ms") or note.get("start_ms") or 0)
    end_ms = int(note.get("end_ms") or start_ms)
    heading = _clock(start_ms)
    if end_ms > start_ms:
        heading += f"–{_clock(end_ms)}"
    lines = [f"### {heading}", ""]
    speech = _nearby_speech(start_ms, segments, end_ms=end_ms)
    if speech:
        lines += ["**同期口播**", "", speech, ""]
    for title, key in (
        ("画面事实", "visible_facts"), ("屏幕文字", "screen_text"), ("动作", "actions"),
        ("镜头与剪辑观察", "shot_notes"), ("模型推断（需复核）", "inferences"),
    ):
        values = note.get(key)
        if not values:
            continue
        lines += [f"**{title}**", ""]
        lines += [f"- {value}" for value in values]
        lines.append("")
    evidence_value = note.get("frame_path") or note.get("video_path") or ""
    evidence_path = Path(str(evidence_value))
    if evidence_path.is_absolute():
        try:
            display = evidence_path.resolve().relative_to(Path(output_dir).resolve()).as_posix()
        except (ValueError, OSError):
            display = evidence_path.name
    else:
        display = str(evidence_value)
    confidence = note.get("confidence")
    suffix = f"；置信度 {confidence:.2f}" if isinstance(confidence, (int, float)) else ""
    kind = "视频" if note.get("evidence_kind") == "video" or note.get("video_path") else "关键帧"
    lines += [f"证据（{kind}）：`{display}`{suffix}", ""]
    return lines


def render_multimodal_transcript(result: dict, output_dir: Path, *, asr_result: dict | None,
                                 vision_result: dict | None) -> Path:
    folder = Path(output_dir)
    destination = folder / "multimodal_transcript.md"
    caption = _read_text(result.get("post_caption_path"))
    transcript = _read_text((asr_result or {}).get("transcript_path"))
    segments = _read_jsonl((asr_result or {}).get("segments_path"))
    notes = _read_jsonl((vision_result or {}).get("visual_notes_path"))
    selection = _read_json((vision_result or {}).get("clip_selection_path"))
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
        f"- 视觉状态：{(vision_result or {}).get('status', '未运行')}",
        f"- 视觉模式：{(vision_result or {}).get('mode', '未指定')}",
        f"- 视觉模型：{(vision_result or {}).get('model', '未使用')}",
        f"- 分析类型：{(vision_result or {}).get('profile', '未指定')}", "",
    ]
    if caption:
        lines += ["## 平台原文案", "", caption, ""]
    lines += ["## 口播/对白", "", transcript or "（没有可用的音频转写。）", ""]
    lines += ["## 视觉时间线", ""]
    if not notes:
        lines.append(f"（没有可用的视觉理解结果。{(vision_result or {}).get('error') or ''}）")
    for note in notes:
        lines.extend(_render_note(note, folder, segments))
    clips = selection.get("clips") if isinstance(selection, dict) else None
    if isinstance(clips, list) and clips:
        lines += ["", "## Agent 选段", ""]
        lines.append(f"- 选段方式：{selection.get('method') or '未知'}")
        for clip in clips:
            start_ms = int(clip.get("start_ms") or 0)
            end_ms = int(clip.get("end_ms") or start_ms)
            reasons = "；".join(clip.get("reasons") or []) or "未注明"
            lines.append(f"- {_clock(start_ms)}–{_clock(end_ms)}：{reasons}")
        duration_ms = int(float(result.get("duration_seconds") or 0) * 1000)
        gaps, cursor, covered = [], 0, 0
        for clip in sorted(clips, key=lambda item: item.get("start_ms", 0)):
            start = max(0, min(duration_ms, int(clip.get("start_ms") or 0)))
            end = max(start, min(duration_ms, int(clip.get("end_ms") or start)))
            if start > cursor:
                gaps.append((cursor, start))
            covered += max(0, end - max(cursor, start))
            cursor = max(cursor, end)
        if cursor < duration_ms:
            gaps.append((cursor, duration_ms))
        if duration_ms:
            lines.append(f"- 送入视觉模型的原视频范围：{covered / 1000:.2f} 秒，占全片 {covered / duration_ms:.1%}。这不是信息准确率或完整率。")
        if gaps:
            lines += ["", "### 未送入视觉模型的区间", "",
                      "这些区间的文字仍可能包含在全文中，但画面没有经过本轮视觉核验；不能将无记录解释为无重要画面。", ""]
            lines += [f"- {_clock(start)}–{_clock(end)}" for start, end in gaps]
    issues = list((vision_result or {}).get("errors") or [])
    if result.get("scene_warning"):
        issues.append({"evidence_ids": ["场景扫描"], "error": result["scene_warning"]})
    if any(segment.get("timestamp_precision") == "chunk" for segment in segments):
        issues.append({"evidence_ids": ["语音时间精度"], "error": "云端ASR按音频块定位；同期口播包含重叠块的全文，不是词句级精确对齐。"})
    if (asr_result or {}).get("error"):
        issues.append({"evidence_ids": ["ASR"], "error": asr_result["error"]})
    for warning in (vision_result or {}).get("warnings") or []:
        issues.append({"evidence_ids": ["选段覆盖"], "error": warning})
    for warning in (asr_result or {}).get("warnings") or []:
        issues.append({"evidence_ids": ["语音/字幕"], "error": warning})
    if issues:
        lines += ["", "## 信息缺口", ""]
        for issue in issues:
            label = "、".join(issue.get("evidence_ids") or issue.get("frame_ids") or []) or "未知证据"
            lines.append(f"- {label}：{issue.get('error') or '视觉分析失败'}")
    mode = (vision_result or {}).get("mode")
    source_note = {
        "keyframes": "“画面事实”“屏幕文字”“动作”来自对应时间点的关键帧。",
        "full-video": "“画面事实”“屏幕文字”“动作”来自压缩后的完整视频代理。",
        "agent-clips": "“画面事实”“屏幕文字”“动作”来自 Agent 选出的关键视频片段。",
    }.get(mode, "视觉观察来自对应的图片或视频证据。")
    lines += ["", "## 证据与使用说明", "",
              f"- {source_note}",
              "- “模型推断”不是视频明示事实，后续使用时应结合原片复核。",
              "- 图片、片段与结构化记录仅用于追溯；下游可直接把本 Markdown 当普通文本处理。", ""]
    destination.write_text("\n".join(lines), encoding="utf-8")
    return destination

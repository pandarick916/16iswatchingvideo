"""Turn model-proposed time ranges into deterministic, bounded clip plans."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Callable

from .cache import read_result, result_path, write_result

SINGLE_PROMPT_CHAR_BUDGET = 30_000
CHUNK_TRANSCRIPT_CHAR_BUDGET = 12_000


def _finite_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _priority(value) -> int:
    number = _finite_number(value)
    return 5 if number is None else min(max(int(round(number)), 1), 10)


def _strings(value) -> list[str]:
    values = value if isinstance(value, list) else [value]
    return [str(item).strip() for item in values if item is not None and str(item).strip()]


def _dedupe(values: list[str]) -> list[str]:
    return list(dict.fromkeys(values))


def _clock(value) -> str:
    number = _finite_number(value)
    if number is None:
        return "??:??:??.???"
    total_ms = max(0, int(round(number)))
    seconds, milliseconds = divmod(total_ms, 1000)
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"


def _widen(start_ms: int, end_ms: int, minimum_ms: int, duration_ms: int) -> tuple[int, int]:
    if end_ms - start_ms >= minimum_ms or duration_ms <= minimum_ms:
        return start_ms, end_ms
    shortage = minimum_ms - (end_ms - start_ms)
    before = min(start_ms, shortage // 2)
    start_ms -= before
    shortage -= before
    end_ms = min(duration_ms, end_ms + shortage)
    if end_ms - start_ms < minimum_ms:
        start_ms = max(0, end_ms - minimum_ms)
    return start_ms, end_ms


def _merge(items: list[dict], gap_ms: int) -> list[dict]:
    merged: list[dict] = []
    for item in sorted(items, key=lambda entry: (entry["start_ms"], entry["end_ms"])):
        if not merged or item["start_ms"] > merged[-1]["end_ms"] + gap_ms:
            merged.append(dict(item))
            continue
        previous = merged[-1]
        previous["end_ms"] = max(previous["end_ms"], item["end_ms"])
        previous["reasons"] = _dedupe([*previous["reasons"], *item["reasons"]])
        previous["evidence"] = _dedupe([*previous["evidence"], *item["evidence"]])
        previous["priority"] = max(previous["priority"], item["priority"])
        previous["sentinel"] = bool(previous.get("sentinel") or item.get("sentinel"))
    return merged


def _sentinel(start_ms: int, end_ms: int, reason: str) -> dict:
    return {"start_ms": start_ms, "end_ms": end_ms, "reasons": [reason],
            "evidence": ["首尾覆盖规则"], "priority": 10, "sentinel": True}


def _budget(items: list[dict], *, max_clips: int, budget_ms: int, min_ms: int) -> list[dict]:
    order = sorted(items, key=lambda item: (0 if item.get("sentinel") else 1,
                                            -int(item.get("priority") or 0), item["start_ms"]))
    selected: list[dict] = []
    used = 0
    candidates = 0
    for item in order:
        if not item.get("sentinel") and candidates >= max_clips:
            continue
        remaining = budget_ms - used
        if remaining <= 0:
            break
        duration = item["end_ms"] - item["start_ms"]
        if duration > remaining:
            if remaining < min_ms:
                continue
            item = {**item, "end_ms": item["start_ms"] + remaining}
            duration = remaining
        selected.append(item)
        used += duration
        if not item.get("sentinel"):
            candidates += 1
    return selected


def _split(item: dict, *, min_ms: int, max_ms: int) -> list[dict]:
    if item["end_ms"] - item["start_ms"] <= max_ms:
        return [dict(item)]
    edges = [item["start_ms"]]
    while item["end_ms"] - edges[-1] > max_ms:
        edges.append(edges[-1] + max_ms)
    edges.append(item["end_ms"])
    if edges[-1] - edges[-2] < min_ms and len(edges) > 2:
        shortage = min_ms - (edges[-1] - edges[-2])
        if edges[-2] - edges[-3] - shortage >= min_ms:
            edges[-2] -= shortage
    pieces = []
    for index in range(len(edges) - 1):
        pieces.append({**item, "start_ms": edges[index], "end_ms": edges[index + 1],
                       "reasons": [*item["reasons"], f"长区间第 {index + 1} 段"]})
    return pieces


def normalize_clip_ranges(raw_ranges: list[dict], *, duration_seconds: float, padding_seconds: float = 2.0,
                          min_seconds: float = 4.0, max_seconds: float = 600.0,
                          merge_gap_seconds: float = 1.0, max_clips: int = 8,
                          max_total_seconds: float = 0.0, add_sentinels: bool = True) -> tuple[list[dict], list[str]]:
    limits = (duration_seconds, padding_seconds, min_seconds, max_seconds, merge_gap_seconds, max_total_seconds)
    if any(not math.isfinite(float(value)) for value in limits) or min_seconds <= 0 or max_seconds < min_seconds or max_total_seconds < 0 or max_clips < 1:
        raise RuntimeError("Invalid clip limits: require finite positive limits, and total seconds >= 0 (0 means unlimited).")
    duration_ms = max(0, int(round(float(duration_seconds) * 1000)))
    if duration_ms <= 0:
        raise RuntimeError("Video duration must be greater than zero for Agent clip selection.")
    padding_ms = max(0, int(round(padding_seconds * 1000)))
    min_ms = max(1, int(round(min_seconds * 1000)))
    max_ms = max(min_ms, int(round(max_seconds * 1000)))
    gap_ms = max(0, int(round(merge_gap_seconds * 1000)))
    budget_ms = duration_ms if max_total_seconds == 0 else int(round(max_total_seconds * 1000))
    if budget_ms <= 0:
        raise RuntimeError("Invalid clip limits: require positive limits, and total seconds >= 0 (0 means unlimited).")
    warnings: list[str] = []
    candidates: list[dict] = []
    for index, raw in enumerate(raw_ranges):
        if not isinstance(raw, dict):
            warnings.append(f"clip[{index}] was not an object and was ignored")
            continue
        start = _finite_number(raw.get("start_ms"))
        end = _finite_number(raw.get("end_ms"))
        if start is None or end is None or start >= end:
            warnings.append(f"clip[{index}] had invalid bounds and was ignored")
            continue
        raw_start, raw_end = int(round(start)), int(round(end))
        if raw_end <= 0 or raw_start >= duration_ms:
            warnings.append(f"clip[{index}] was completely outside the video and was ignored")
            continue
        begin = max(0, min(duration_ms, raw_start - padding_ms))
        finish = max(0, min(duration_ms, raw_end + padding_ms))
        begin, finish = _widen(begin, finish, min_ms, duration_ms)
        if begin >= finish:
            warnings.append(f"clip[{index}] became empty after normalization and was ignored")
            continue
        candidates.append({
            "start_ms": begin, "end_ms": finish,
            "reasons": _strings(raw.get("reason")), "evidence": _strings(raw.get("evidence")),
            "priority": _priority(raw.get("priority")), "sentinel": False,
        })
    merged = _merge(candidates, gap_ms)
    if add_sentinels:
        sentinel_ms = min(max_ms, max(min_ms, min(8000, duration_ms)))
        if not any(item["start_ms"] <= min(2000, duration_ms) for item in merged):
            merged.append(_sentinel(0, sentinel_ms, "开头哨兵"))
        if not any(item["end_ms"] >= max(0, duration_ms - 2000) for item in merged):
            merged.append(_sentinel(max(0, duration_ms - sentinel_ms), duration_ms, "结尾哨兵"))
        merged = _merge(sorted(merged, key=lambda item: (item["start_ms"], item["end_ms"])), gap_ms)
    chosen = _budget(merged, max_clips=max_clips, budget_ms=budget_ms, min_ms=min_ms)
    for item in merged:
        covered = sorted(
            (max(item["start_ms"], piece["start_ms"]), min(item["end_ms"], piece["end_ms"]))
            for piece in chosen if piece["end_ms"] > item["start_ms"] and piece["start_ms"] < item["end_ms"]
        )
        cursor = item["start_ms"]
        for begin, finish in covered:
            if begin > cursor:
                warnings.append(f"Unselected by explicit duration/candidate limits: {cursor}–{begin} ms")
            cursor = max(cursor, finish)
        if cursor < item["end_ms"]:
            warnings.append(f"Unselected by explicit duration/candidate limits: {cursor}–{item['end_ms']} ms")
    pieces: list[dict] = []
    for item in chosen:
        pieces.extend(_split(item, min_ms=min_ms, max_ms=max_ms))
    pieces.sort(key=lambda item: (item["start_ms"], item["end_ms"]))
    clips = []
    for index, item in enumerate(pieces, start=1):
        clips.append({
            "id": f"clip-{index:03d}", "start_ms": item["start_ms"], "end_ms": item["end_ms"],
            "duration_ms": item["end_ms"] - item["start_ms"], "reasons": item["reasons"],
            "evidence": item["evidence"], "priority": item["priority"],
            "sentinel": bool(item.get("sentinel")),
        })
    return clips, warnings


def build_selection_prompt(*, transcript_segments: list[dict], caption: str, duration_seconds: float,
                           scene_timestamps: list[float], profile: str, custom_prompt: str | None,
                           max_clips: int, max_total_seconds: float) -> str:
    transcript = "\n".join(
        json.dumps({
            "start_ms": item.get("start_ms"), "end_ms": item.get("end_ms"),
            "precision": item.get("timestamp_precision", "segment"),
            "text": str(item.get("text") or "").strip(),
        }, ensure_ascii=False)
        for item in transcript_segments if str(item.get("text") or "").strip()
    ) or "（没有可用的时间戳转写。）"
    scenes = ", ".join(f"{float(value):.3f}s" for value in scene_timestamps) or "无"
    extra = f"\n额外要求：{custom_prompt}" if custom_prompt else ""
    return (
        "你是视频证据选段助手。目标是从完整时间戳文案、平台文案和场景切换点中，"
        "挑出最值得交给视觉模型复核的连续区间。不要只挑口播密集处：静默演示、B-roll、"
        "产品界面、画面反转和片头片尾都可能关键。区间必须能由给定文案或场景信号支持，"
        "不得编造时间；能合并的相邻内容合并，重复卖点只保留一次；开头和结尾保留必要上下文。"
        f"\n分析类型：{profile}"
        f"\n视频时长：{duration_seconds:.3f}s"
        f"\n最多区间：{max_clips}"
        f"\n总时长上限：{max_total_seconds:.3f}s（0 表示不额外限制）"
        f"\n平台文案：\n{caption or '（无）'}"
        f"\n场景切换时间点：{scenes}"
        f"\n完整时间戳文案：\n{transcript}"
        f"{extra}\n"
        "只返回 JSON，不要 Markdown。格式："
        '{"clips":[{"start_ms":0,"end_ms":10000,"reason":"为什么重要",'
        '"evidence":"文案或场景依据","priority":1}]}。'
        "priority 为 1–10，10 最高；reason 与 evidence 各一句短句。"
        "带 chunk 精度的转写只用于定位音频块，不能据此声称词句精确时刻。\n"
    )


def _split_transcript_chunks(segments: list[dict], char_budget: int) -> list[list[dict]]:
    if char_budget <= 0:
        raise RuntimeError("Transcript chunk character budget must be greater than zero.")
    groups: list[list[dict]] = []
    current: list[dict] = []
    used = 0
    for segment in segments:
        cost = len(str(segment.get("text") or "").strip()) + 100
        if current and used + cost > char_budget:
            groups.append(current)
            current, used = [], 0
        current.append(segment)
        used += cost
    if current:
        groups.append(current)
    return groups


def _select_hierarchical(*, transcript_segments, caption, duration_seconds, scene_timestamps, profile,
                         custom_prompt, padding_seconds, min_seconds, max_seconds, merge_gap_seconds,
                         max_clips, max_total_seconds, cache_dir, force, model, thinking, backend,
                         progress, request_selection):
    groups = _split_transcript_chunks(transcript_segments, CHUNK_TRANSCRIPT_CHAR_BUDGET)
    prompts = []
    bounds = []
    for index, group in enumerate(groups, start=1):
        begin, finish = int(group[0]["start_ms"]), int(group[-1]["end_ms"])
        local_scenes = [value for value in scene_timestamps if begin / 1000 - 2 <= value <= finish / 1000 + 2]
        prompt = build_selection_prompt(
            transcript_segments=group, caption=caption, duration_seconds=duration_seconds,
            scene_timestamps=local_scenes, profile=profile, custom_prompt=custom_prompt,
            max_clips=max_clips, max_total_seconds=max_total_seconds,
        )
        prompt += (
            f"\n本请求只覆盖全片第 {index}/{len(groups)} 段，源时间约 {begin / 1000:.3f}–{finish / 1000:.3f}s。"
            "只返回本段内有依据的区间；本段没有值得复核的内容时返回 {\"clips\":[]}。\n"
        )
        prompts.append(prompt)
        bounds.append((begin, finish))
    checkpoint = None
    if cache_dir:
        checkpoint = result_path(cache_dir, {
            "backend": backend, "model": model, "thinking": thinking, "mode": "hierarchical",
            "chunk_prompts": prompts, "version": 5,
        })
    payload = read_result(checkpoint) if checkpoint and not force else None
    if payload is None:
        merged_raw: list[dict] = []
        for index, (prompt, (begin, finish)) in enumerate(zip(prompts, bounds), start=1):
            if progress:
                progress(f"Agent：分段选段 [{index}/{len(prompts)}] {begin / 1000:.1f}–{finish / 1000:.1f}s")
            response = request_selection(prompt)
            raw = response.get("clips")
            if not isinstance(raw, list):
                raise RuntimeError(f"{backend} hierarchical selection chunk {index} did not include a clips array.")
            for item in raw:
                if not isinstance(item, dict):
                    continue
                start, end = _finite_number(item.get("start_ms")), _finite_number(item.get("end_ms"))
                if start is None or end is None:
                    continue
                clipped_start = max(begin, int(round(start)))
                clipped_end = min(finish, int(round(end)))
                if clipped_end > clipped_start:
                    merged_raw.append({**item, "start_ms": clipped_start, "end_ms": clipped_end})
        payload = {"clips": merged_raw, "hierarchical": {"chunks": len(groups)}}
        if checkpoint:
            write_result(checkpoint, payload)
    elif progress:
        progress("Agent：复用已完成的分段选段与合并结果")
    raw_ranges = payload.get("clips")
    if not isinstance(raw_ranges, list):
        raise RuntimeError(f"{backend} hierarchical selection response did not include a clips array.")
    clips, warnings = normalize_clip_ranges(
        raw_ranges, duration_seconds=duration_seconds, padding_seconds=padding_seconds,
        min_seconds=min_seconds, max_seconds=max_seconds, merge_gap_seconds=merge_gap_seconds,
        max_clips=max_clips, max_total_seconds=max_total_seconds,
    )
    if not clips:
        raise RuntimeError(f"{backend} hierarchical selection did not produce any usable clip ranges.")
    return clips, warnings, "agent-hierarchical"


def select_important_ranges(*, transcript_segments, caption, duration_seconds, scene_timestamps, model,
                            profile, custom_prompt, padding_seconds=2.0, min_seconds=4.0,
                            max_seconds=600.0, max_clips=8, max_total_seconds=0.0,
                            merge_gap_seconds=1.0, cache_dir=None, force=False,
                            thinking="disabled", progress=None, request_json=None,
                            backend="doubao", max_prompt_chars=SINGLE_PROMPT_CHAR_BUDGET):
    timestamped = [
        item for item in transcript_segments
        if isinstance(item.get("start_ms"), int) and isinstance(item.get("end_ms"), int)
        and item["end_ms"] > item["start_ms"] and str(item.get("text") or "").strip()
    ]
    if not timestamped:
        raw = [
            {"start_ms": max(0, int(round(seconds * 1000)) - 2500),
             "end_ms": int(round(seconds * 1000)) + 2500,
             "reason": "场景切换兜底候选", "evidence": f"scene@{seconds:.3f}s", "priority": 5}
            for seconds in scene_timestamps
        ]
        clips, warnings = normalize_clip_ranges(
            raw, duration_seconds=duration_seconds, padding_seconds=0,
            min_seconds=min_seconds, max_seconds=max_seconds, merge_gap_seconds=merge_gap_seconds,
            max_clips=max_clips, max_total_seconds=max_total_seconds,
        )
        warnings.insert(0, "No timestamped transcript was available; clips were selected from scene changes and sentinels, not by the Agent model.")
        return clips, warnings, "scene-fallback"
    prompt = build_selection_prompt(
        transcript_segments=timestamped, caption=caption, duration_seconds=duration_seconds,
        scene_timestamps=scene_timestamps, profile=profile, custom_prompt=custom_prompt,
        max_clips=max_clips, max_total_seconds=max_total_seconds,
    )
    if request_json is None:
        from .doubao import request_text_json as request_json

    def ask(text: str) -> dict:
        try:
            return request_json(text, model=model, thinking=thinking)
        except RuntimeError as error:
            if "not a valid JSON object" not in str(error):
                raise
            if progress:
                progress("Agent：返回格式无效，按严格 JSON 格式重试一次")
            return request_json(
                text + "\n格式纠正：必须返回合法 JSON；键名使用双引号，键值之间用冒号。只输出对象，不加解释。",
                model=model, thinking=thinking,
            )

    if len(prompt) > max_prompt_chars:
        if progress:
            progress(f"Agent：完整文案提示约 {len(prompt)} 字符，超过单次预算 {max_prompt_chars}；启用分段选段再由规则合并")
        return _select_hierarchical(
            transcript_segments=timestamped, caption=caption, duration_seconds=duration_seconds,
            scene_timestamps=scene_timestamps, profile=profile, custom_prompt=custom_prompt,
            padding_seconds=padding_seconds, min_seconds=min_seconds, max_seconds=max_seconds,
            merge_gap_seconds=merge_gap_seconds, max_clips=max_clips, max_total_seconds=max_total_seconds,
            cache_dir=Path(cache_dir) if cache_dir else None, force=force, model=model,
            thinking=thinking, backend=backend, progress=progress, request_selection=ask,
        )
    checkpoint = result_path(cache_dir, {
        "backend": backend, "model": model, "prompt": prompt, "thinking": thinking, "version": 4,
    }) if cache_dir else None
    payload = read_result(checkpoint) if checkpoint and not force else None
    if payload is None:
        if progress:
            progress("Agent：分析完整文案，生成初步选段")
        payload = ask(prompt)
        if checkpoint:
            write_result(checkpoint, payload)
    elif progress:
        progress("Agent：复用已完成的选段及遗漏复核")
    raw_ranges = payload.get("clips")
    if not isinstance(raw_ranges, list):
        raise RuntimeError(f"{backend} Agent selection response did not include a clips array.")
    clips, warnings = normalize_clip_ranges(
        raw_ranges, duration_seconds=duration_seconds, padding_seconds=padding_seconds,
        min_seconds=min_seconds, max_seconds=max_seconds, merge_gap_seconds=merge_gap_seconds,
        max_clips=max_clips, max_total_seconds=max_total_seconds,
    )
    if not clips:
        raise RuntimeError(f"{backend} Agent selection did not produce any usable clip ranges.")
    return clips, warnings, "agent"

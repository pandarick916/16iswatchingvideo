"""Coordinate keyframe, complete-video and Agent-clip evidence modes."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Callable, TextIO

from . import longcat as longcat_provider
from .clip_selector import normalize_clip_ranges, select_important_ranges
from .clipper import cut_clips
from .doubao import DOUBAO_DEFAULT_MODEL, DOUBAO_DEFAULT_VIDEO_MODEL, analyze_frames, analyze_video_files
from .frame_sampler import detect_scene_timestamps, probe_duration, sample_frames
from .interaction import confirm_cloud_upload
from .planner import build_vision_plan, update_plan_confirmation, write_vision_plan
from .video_preparer import create_visual_proxy


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def _read_jsonl(path: str | Path | None) -> list[dict]:
    if not path:
        return []
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    result = []
    for line in lines:
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            result.append(item)
    return result


def _size(path) -> int:
    if not path:
        return 0
    try:
        return Path(path).stat().st_size
    except OSError:
        return 0


def _portable(records: list[dict], folder: Path) -> list[dict]:
    converted = []
    for record in records:
        item = dict(record)
        for key in ("path", "frame_path", "video_path"):
            value = item.get(key)
            if not value:
                continue
            path = Path(str(value))
            try:
                item[key] = path.resolve().relative_to(Path(folder).resolve()).as_posix()
            except (OSError, ValueError):
                item[key] = path.name
        converted.append(item)
    return converted


def _status(notes: list[dict], errors: list[dict]) -> str:
    if notes and not errors:
        return "done"
    return "partial" if notes else "failed"


def _has_key(backend: str) -> bool:
    return bool(os.environ.get("LONGCAT_API_KEY" if backend == "longcat" else "ARK_API_KEY"))


def _missing(backend: str, part: str) -> str:
    variable = "LONGCAT_API_KEY" if backend == "longcat" else "ARK_API_KEY"
    return f"{variable} is not set; {part}, but nothing was sent to the visual model."


def _plan_and_gate(plan, *, upload_confirmed, public_confirmed, plan_only, interactive, input_fn, output):
    allowed = confirm_cloud_upload(
        plan, confirmed=upload_confirmed, plan_only=plan_only,
        public_confirmed=public_confirmed, interactive=interactive, input_fn=input_fn, output=output,
    )
    if not allowed:
        state = "planned" if plan_only else "skipped"
        update_plan_confirmation(plan, confirmed=False, status=state)
        return False, state
    update_plan_confirmation(plan, confirmed=True, status="in_progress")
    return True, None


def run_vision(video_path: Path, output_dir: Path, *, backend: str = "auto", mode: str = "keyframes",
               model: str | None = None, video_model: str | None = None, profile: str = "knowledge",
               interval_seconds: float = 10.0, max_frames: int = 24, scene_threshold: float = 0.32,
               batch_size: int = 4, prompt: str | None = None, video_fps: float = 0.5,
               duration_seconds: float | None = None, transcript_segments_path=None, caption: str = "",
               max_clips: int = 8, max_clip_seconds: float = 600.0, max_total_clip_seconds: float = 0.0,
               clip_padding_seconds: float = 2.0, video_concurrency: int = 4, upload_confirmed: bool = False,
               public_confirmed: bool = False, plan_only: bool = False, interactive: bool | None = None,
               input_fn: Callable[[str], str] = input, output: TextIO | None = None, force: bool = False,
               thinking: str = "disabled", precomputed_scene_times: list[float] | None = None) -> dict:
    path = Path(video_path)
    folder = Path(output_dir)
    if backend == "none":
        return {"status": "skipped", "backend": "none", "mode": mode, "frame_count": 0}
    if backend == "auto":
        backend = "doubao" if os.environ.get("ARK_API_KEY") else ("longcat" if os.environ.get("LONGCAT_API_KEY") else "doubao")
    if backend not in {"doubao", "longcat"}:
        return {"status": "failed", "backend": backend, "mode": mode, "error": f"Unsupported vision backend: {backend}"}
    if backend == "longcat":
        model = model or longcat_provider.LONGCAT_DEFAULT_MODEL
        video_model = video_model or longcat_provider.LONGCAT_DEFAULT_MODEL
    else:
        model = model or DOUBAO_DEFAULT_MODEL
        video_model = video_model or os.environ.get("DOUBAO_VIDEO_MODEL", DOUBAO_DEFAULT_VIDEO_MODEL)
    stream = output or sys.stderr
    common = dict(backend=backend, model=model, video_model=video_model, profile=profile, prompt=prompt,
                  upload_confirmed=upload_confirmed, public_confirmed=public_confirmed, plan_only=plan_only,
                  interactive=interactive, input_fn=input_fn, output=stream, force=force, thinking=thinking)
    if mode == "keyframes":
        return _keyframes(path, folder, interval_seconds=interval_seconds, max_frames=max_frames,
                          scene_threshold=scene_threshold, batch_size=batch_size, **common)
    if mode == "full-video":
        return _full_video(path, folder, video_fps=video_fps, max_clip_seconds=max_clip_seconds,
                           video_concurrency=video_concurrency, duration_seconds=duration_seconds, **common)
    if mode == "agent-clips":
        return _agent_clips(path, folder, video_fps=video_fps, scene_threshold=scene_threshold,
                            duration_seconds=duration_seconds, transcript_segments_path=transcript_segments_path,
                            caption=caption, max_clips=max_clips, max_clip_seconds=max_clip_seconds,
                            max_total_clip_seconds=max_total_clip_seconds, clip_padding_seconds=clip_padding_seconds,
                            video_concurrency=video_concurrency, precomputed_scene_times=precomputed_scene_times,
                            **common)
    return {"status": "failed", "backend": backend, "mode": mode, "error": f"Unsupported vision mode: {mode}"}


def _keyframes(path, folder, *, backend, model, video_model, profile, prompt, upload_confirmed,
               public_confirmed, plan_only, interactive, input_fn, output, force, thinking,
               interval_seconds, max_frames, scene_threshold, batch_size):
    try:
        frames, sampling = sample_frames(path, folder, interval_seconds=interval_seconds,
                                         max_frames=max_frames, scene_threshold=scene_threshold)
    except RuntimeError as error:
        return {"status": "failed", "backend": backend, "mode": "keyframes", "error": str(error), "frame_count": 0}
    frames_path = folder / "frames.jsonl"
    _write_jsonl(frames_path, _portable(frames, folder))
    items = [{
        "kind": "image", "id": frame["id"], "path": frame["path"],
        "size_bytes": _size(frame["path"]), "duration_seconds": 0,
        "start_ms": frame["timestamp_ms"], "end_ms": frame["timestamp_ms"],
    } for frame in frames]
    if prompt:
        items.append({"kind": "text", "label": "custom vision prompt", "character_count": len(prompt)})
    plan = build_vision_plan(mode="keyframes", backend=backend, model=model, profile=profile,
                             source_path=path, upload_items=items,
                             limitations=["关键帧之间的动作、转场和短暂画面可能缺失。"])
    plan_path = write_vision_plan(folder, plan)
    base = {"backend": backend, "mode": "keyframes", "model": model, "profile": profile,
            "frame_count": len(frames), "frames_path": str(frames_path),
            "vision_plan_path": str(plan_path), "sampling": sampling}
    if plan_only:
        confirm_cloud_upload(plan, confirmed=upload_confirmed, plan_only=True,
                             public_confirmed=public_confirmed, interactive=interactive,
                             input_fn=input_fn, output=output)
        update_plan_confirmation(plan, confirmed=False, status="planned")
        write_vision_plan(folder, plan)
        return {**base, "status": "planned", "visual_notes_path": None}
    if not _has_key(backend):
        return {**base, "status": "partial", "visual_notes_path": None,
                "error": _missing(backend, "keyframes and the upload plan were created")}
    allowed, state = _plan_and_gate(plan, upload_confirmed=upload_confirmed, public_confirmed=public_confirmed,
                                    plan_only=plan_only, interactive=interactive, input_fn=input_fn, output=output)
    if not allowed:
        write_vision_plan(folder, plan)
        return {**base, "status": state, "visual_notes_path": None}
    write_vision_plan(folder, plan)
    analyzer = analyze_frames if backend == "doubao" else longcat_provider.analyze_frames
    notes, errors = analyzer(frames, model=model, profile=profile, custom_prompt=prompt, batch_size=batch_size)
    notes_path = folder / "visual_notes.jsonl"
    _write_jsonl(notes_path, _portable(notes, folder))
    state = _status(notes, errors)
    update_plan_confirmation(plan, confirmed=True, status=state)
    write_vision_plan(folder, plan)
    return {**base, "status": state, "analyzed_frame_count": len(notes),
            "visual_notes_path": str(notes_path), "errors": errors}


def _full_video(path, folder, *, backend, model, video_model, profile, prompt, video_fps,
                upload_confirmed, public_confirmed, plan_only, interactive, input_fn, output,
                force, thinking, max_clip_seconds, video_concurrency, duration_seconds):
    try:
        duration = float(duration_seconds or probe_duration(path))
        if duration > max_clip_seconds:
            ranges, _ = normalize_clip_ranges(
                [{"start_ms": 0, "end_ms": round(duration * 1000), "reason": "完整视频覆盖"}],
                duration_seconds=duration, padding_seconds=0, max_seconds=max_clip_seconds,
                max_total_seconds=0, add_sentinels=False,
            )
            chunks = cut_clips(path, folder, ranges)
            proxy = {"path": None, "chunked": True}
        else:
            proxy = create_visual_proxy(path, folder)
            chunks = [{"id": "full-video-proxy", "path": proxy["path"], "start_ms": 0,
                       "end_ms": round(duration * 1000), "media_probe": proxy.get("media_probe") or {}}]
    except RuntimeError as error:
        return {"status": "failed", "backend": backend, "mode": "full-video", "model": model, "error": str(error)}
    items = []
    for chunk in chunks:
        media = chunk.get("media_probe") or {}
        item = {**chunk, "kind": "video", "size_bytes": media.get("size_bytes") or _size(chunk["path"]),
                "duration_seconds": media.get("duration_seconds") or (chunk["end_ms"] - chunk["start_ms"]) / 1000,
                "contains_audio": bool(media.get("has_audio"))}
        if backend == "doubao":
            item["preprocess_fps"] = video_fps
        items.append(item)
    plan_items = list(items)
    if prompt:
        plan_items.append({"kind": "text", "label": "custom vision prompt", "character_count": len(prompt)})
    limitations = [
        "上传的是 720p H.264 视觉代理；源视频含音轨时保留 AAC。压缩可能损失微小文字或极快动作细节。",
        f"模型预处理按 {video_fps:g} fps 采样，不等于逐帧观看，短动作与快速转场仍可能缺失。",
    ]
    if backend == "longcat":
        limitations.append("LongCat 服务端自行决定视频抽帧策略；每个视频必须小于 100 MB、短于 3600 秒。")
        limitations.append("本地视频会上传到 Uguu 公网临时空间，并以 HTTPS URL 交给 LongCat；约 3 小时后自动删除。")
    plan = build_vision_plan(mode="full-video", backend=backend, model=video_model, profile=profile,
                             source_path=path, upload_items=plan_items,
                             limits={"max_clip_seconds": max_clip_seconds, "video_concurrency": video_concurrency},
                             limitations=limitations)
    plan_path = write_vision_plan(folder, plan)
    base = {"backend": backend, "mode": "full-video", "model": video_model, "profile": profile,
            "proxy_path": proxy["path"], "proxy": proxy, "clip_count": len(items),
            "video_concurrency": video_concurrency, "vision_plan_path": str(plan_path), "frame_count": 0}
    if plan_only:
        confirm_cloud_upload(plan, confirmed=upload_confirmed, plan_only=True,
                             public_confirmed=public_confirmed, interactive=interactive,
                             input_fn=input_fn, output=output)
        update_plan_confirmation(plan, confirmed=False, status="planned")
        write_vision_plan(folder, plan)
        return {**base, "status": "planned", "visual_notes_path": None}
    if not _has_key(backend):
        return {**base, "status": "partial", "visual_notes_path": None,
                "error": _missing(backend, "the complete-video proxy and upload plan were created")}
    allowed, state = _plan_and_gate(plan, upload_confirmed=upload_confirmed, public_confirmed=public_confirmed,
                                    plan_only=plan_only, interactive=interactive, input_fn=input_fn, output=output)
    if not allowed:
        write_vision_plan(folder, plan)
        return {**base, "status": state, "visual_notes_path": None}
    write_vision_plan(folder, plan)
    analyzer = analyze_video_files if backend == "doubao" else longcat_provider.analyze_video_files
    notes, errors = analyzer(
        items, model=video_model, profile=profile, custom_prompt=prompt, fps=video_fps,
        concurrency=video_concurrency, cache_dir=folder / "vision" / "analysis-cache" / backend,
        force=force, thinking=thinking, progress=lambda message: print(message, file=output, flush=True),
    )
    notes_path = folder / "visual_notes.jsonl"
    _write_jsonl(notes_path, _portable(notes, folder))
    state = _status(notes, errors)
    update_plan_confirmation(plan, confirmed=True, status=state)
    write_vision_plan(folder, plan)
    return {**base, "status": state, "visual_notes_path": str(notes_path), "errors": errors}


def _agent_clips(path, folder, *, backend, model, video_model, profile, prompt, video_fps, scene_threshold,
                 duration_seconds, transcript_segments_path, caption, max_clips, max_clip_seconds,
                 max_total_clip_seconds, clip_padding_seconds, video_concurrency, upload_confirmed,
                 public_confirmed, plan_only, interactive, input_fn, output, force, thinking,
                 precomputed_scene_times):
    timings = {}
    started = time.monotonic()
    try:
        duration = float(duration_seconds or probe_duration(path))
        scenes = precomputed_scene_times
        if scenes is None:
            scenes = detect_scene_timestamps(path, scene_threshold=scene_threshold,
                                             cache_dir=folder / "vision" / "scene-cache", force=force)
        timings["scene_seconds"] = round(time.monotonic() - started, 3)
    except RuntimeError as error:
        return {"status": "failed", "backend": backend, "mode": "agent-clips", "error": str(error)}
    segments = _read_jsonl(transcript_segments_path)
    timestamped = [item for item in segments
                   if isinstance(item.get("start_ms"), int) and isinstance(item.get("end_ms"), int)
                   and item["end_ms"] > item["start_ms"] and str(item.get("text") or "").strip()]
    characters = sum(len(str(item.get("text") or "")) for item in timestamped)
    limits = {"max_clips": max_clips, "max_clip_seconds": max_clip_seconds,
              "max_total_seconds": max_total_clip_seconds, "padding_seconds": clip_padding_seconds,
              "video_concurrency": video_concurrency}
    selection_items, limitations = [], []
    if timestamped:
        limitations.append("初选有未覆盖区间时，最多追加一次使用相同来源文案的遗漏复核；不是全片逐帧核验。")
        selection_items = [
            {"kind": "transcript", "label": "timestamped transcript", "character_count": characters},
            {"kind": "caption", "label": "platform caption", "character_count": len(caption)},
            {"kind": "text", "label": "scene timestamps", "character_count": len(json.dumps(scenes))},
        ]
        if prompt:
            selection_items.append({"kind": "text", "label": "custom vision prompt", "character_count": len(prompt)})
    else:
        limitations.append("没有可靠的时间戳文案；将使用场景切换与首尾哨兵做本地兜底选段。")
    selection_plan = build_vision_plan(
        mode="agent-clips", stage="selection", backend=backend, model=model, profile=profile,
        source_path=path, upload_items=selection_items, limits=limits, limitations=limitations,
    )
    selection_plan_path = write_vision_plan(folder, selection_plan, filename="vision_selection_plan.json")
    base = {"backend": backend, "mode": "agent-clips", "model": video_model, "selection_model": model,
            "profile": profile, "stage": "selection", "selection_plan_path": str(selection_plan_path), "frame_count": 0}
    if plan_only and timestamped:
        confirm_cloud_upload(selection_plan, confirmed=upload_confirmed, plan_only=True,
                             public_confirmed=public_confirmed, interactive=interactive,
                             input_fn=input_fn, output=output)
        update_plan_confirmation(selection_plan, confirmed=False, status="planned")
        write_vision_plan(folder, selection_plan, filename="vision_selection_plan.json")
        return {**base, "status": "planned", "vision_plan_path": str(selection_plan_path), "visual_notes_path": None}
    if timestamped:
        if not _has_key(backend):
            return {**base, "status": "partial", "vision_plan_path": str(selection_plan_path),
                    "visual_notes_path": None,
                    "error": _missing(backend, "the Agent selection plan was created")}
        allowed, _ = _plan_and_gate(selection_plan, upload_confirmed=upload_confirmed,
                                    public_confirmed=public_confirmed, plan_only=False,
                                    interactive=interactive, input_fn=input_fn, output=output)
        if not allowed:
            update_plan_confirmation(selection_plan, confirmed=False, status="skipped")
            write_vision_plan(folder, selection_plan, filename="vision_selection_plan.json")
            return {**base, "status": "skipped", "vision_plan_path": str(selection_plan_path), "visual_notes_path": None}
        write_vision_plan(folder, selection_plan, filename="vision_selection_plan.json")
    try:
        began = time.monotonic()
        clips, warnings, method = select_important_ranges(
            transcript_segments=segments, caption=caption, duration_seconds=duration,
            scene_timestamps=scenes, model=model, profile=profile, custom_prompt=prompt,
            padding_seconds=clip_padding_seconds, max_seconds=max_clip_seconds, max_clips=max_clips,
            max_total_seconds=max_total_clip_seconds, cache_dir=folder / "vision" / "selection-cache",
            force=force, thinking=thinking,
            progress=lambda message: print(message, file=output, flush=True),
            request_json=(None if backend == "doubao" else longcat_provider.request_text_json), backend=backend,
        )
        timings["selection_seconds"] = round(time.monotonic() - began, 3)
        clip_items = cut_clips(path, folder, clips)
    except RuntimeError as error:
        if timestamped:
            update_plan_confirmation(selection_plan, confirmed=True, status="failed")
            write_vision_plan(folder, selection_plan, filename="vision_selection_plan.json")
        return {**base, "status": "failed", "vision_plan_path": str(selection_plan_path), "error": str(error)}
    if timestamped:
        update_plan_confirmation(selection_plan, confirmed=True, status="done")
    else:
        update_plan_confirmation(selection_plan, confirmed=False, status="done")
    write_vision_plan(folder, selection_plan, filename="vision_selection_plan.json")
    selection_path = folder / "clip_selection.json"
    selection_path.write_text(json.dumps({
        "schema_version": 1, "method": method, "scene_timestamps": scenes,
        "warnings": warnings, "clips": _portable(clip_items, folder),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    upload_items = []
    for item in clip_items:
        media = item.get("media_probe") or {}
        upload = {"kind": "video", "id": item.get("id"), "path": item.get("path"),
                  "size_bytes": media.get("size_bytes") or _size(item.get("path")),
                  "duration_seconds": media.get("duration_seconds") or item.get("duration_ms", 0) / 1000,
                  "start_ms": item.get("start_ms"), "end_ms": item.get("end_ms"),
                  "contains_audio": bool(media.get("has_audio"))}
        if backend == "doubao":
            upload["preprocess_fps"] = video_fps
        upload_items.append(upload)
    if prompt:
        upload_items.append({"kind": "text", "label": "custom vision prompt", "character_count": len(prompt)})
    plan = build_vision_plan(
        mode="agent-clips", stage="clip-analysis", backend=backend, model=video_model, profile=profile,
        source_path=path, upload_items=upload_items, limits=limits,
        limitations=[*warnings,
                     f"视频片段在源含音轨时保留 AAC；模型预处理按 {video_fps:g} fps 采样，不等于逐帧观看。",
                     f"最多同时分析 {video_concurrency} 个视频片段；每个片段独立上传。"],
    )
    plan_path = write_vision_plan(folder, plan)
    prepared = {
        **base, "timings": timings,
        "selected_duration_seconds": sum(clip["end_ms"] - clip["start_ms"] for clip in clips) / 1000,
        "selection_coverage": round(sum(clip["end_ms"] - clip["start_ms"] for clip in clips) / (duration * 1000), 4),
        "stage": "clip-analysis", "selection_method": method, "clip_count": len(clip_items),
        "clip_selection_path": str(selection_path), "vision_plan_path": str(plan_path),
        "warnings": warnings, "video_concurrency": video_concurrency,
    }
    if plan_only:
        confirm_cloud_upload(plan, confirmed=upload_confirmed, plan_only=True,
                             public_confirmed=public_confirmed, interactive=interactive,
                             input_fn=input_fn, output=output)
        update_plan_confirmation(plan, confirmed=False, status="planned")
        write_vision_plan(folder, plan)
        return {**prepared, "status": "planned", "visual_notes_path": None}
    if not _has_key(backend):
        return {**prepared, "status": "partial", "visual_notes_path": None,
                "error": _missing(backend, "clips were prepared locally")}
    allowed, state = _plan_and_gate(plan, upload_confirmed=upload_confirmed, public_confirmed=public_confirmed,
                                    plan_only=False, interactive=interactive, input_fn=input_fn, output=output)
    if not allowed:
        write_vision_plan(folder, plan)
        return {**prepared, "status": state, "visual_notes_path": None}
    write_vision_plan(folder, plan)
    analyzer = analyze_video_files if backend == "doubao" else longcat_provider.analyze_video_files
    notes, errors = analyzer(
        clip_items, model=video_model, profile=profile, custom_prompt=prompt, fps=video_fps,
        concurrency=video_concurrency, cache_dir=folder / "vision" / "analysis-cache" / backend,
        force=force, thinking=thinking, progress=lambda message: print(message, file=output, flush=True),
    )
    notes_path = folder / "visual_notes.jsonl"
    _write_jsonl(notes_path, _portable(notes, folder))
    state = _status(notes, errors)
    update_plan_confirmation(plan, confirmed=True, status=state)
    write_vision_plan(folder, plan)
    return {**prepared, "status": state, "visual_notes_path": str(notes_path), "errors": errors}

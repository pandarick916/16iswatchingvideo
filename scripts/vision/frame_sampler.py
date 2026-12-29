"""Extract a small, bounded set of visual frames for analysis."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from .frame_quality import LOW_QUALITY_SCORE, score_image

_PTS = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


def probe_duration(video_path: Path) -> float:
    executable = shutil.which("ffprobe")
    if not executable:
        raise RuntimeError("ffprobe is required for frame extraction but was not found.")
    try:
        finished = subprocess.run(
            [executable, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, check=False,
        )
    except subprocess.TimeoutExpired as missing:
        raise RuntimeError("ffprobe duration check timed out after 60 seconds.") from missing
    if finished.returncode != 0:
        raise RuntimeError(f"ffprobe duration check failed: {finished.stderr.strip()}")
    try:
        value = float((json.loads(finished.stdout).get("format") or {}).get("duration"))
    except (TypeError, ValueError, json.JSONDecodeError) as broken:
        raise RuntimeError("Could not determine video duration for frame extraction.") from broken
    if value <= 0:
        raise RuntimeError("Video duration must be greater than zero.")
    return value


def detect_scene_timestamps(video_path: Path, *, scene_threshold: float, cache_dir: Path | None = None,
                            force: bool = False) -> list[float]:
    from .cache import read_result, result_path, source_fingerprint, write_result

    checkpoint = None
    if cache_dir is not None:
        checkpoint = result_path(cache_dir, {
            "source": source_fingerprint(video_path), "threshold": scene_threshold,
            "width": 320, "fps": 2, "schema": 2,
        })
        cached = read_result(checkpoint) if not force else None
        if cached is not None and isinstance(cached.get("timestamps"), list):
            return cached["timestamps"]
    executable = shutil.which("ffmpeg")
    if not executable:
        raise RuntimeError("ffmpeg is required for scene detection but was not found.")
    threshold = min(max(scene_threshold, 0.05), 0.95)
    try:
        finished = subprocess.run(
            [executable, "-hide_banner", "-i", str(video_path), "-an", "-vf",
             f"fps=2,scale=320:-2,select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=600, check=False,
        )
    except subprocess.TimeoutExpired as missing:
        raise RuntimeError("ffmpeg scene detection timed out after 600 seconds.") from missing
    if finished.returncode != 0:
        raise RuntimeError(f"ffmpeg scene detection failed: {(finished.stderr or '').strip()}")
    timestamps = sorted({round(float(item), 3) for item in _PTS.findall(finished.stderr or "")})
    if checkpoint is not None:
        write_result(checkpoint, {"timestamps": timestamps})
    return timestamps


def extract_frame(video_path: Path, seconds: float, destination: Path) -> None:
    executable = shutil.which("ffmpeg")
    if not executable:
        raise RuntimeError("ffmpeg is required for frame extraction but was not found.")
    temp_destination = Path(destination)
    temp_destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        finished = subprocess.run(
            [executable, "-y", "-hide_banner", "-loglevel", "error",
             "-ss", f"{seconds:.3f}", "-i", str(video_path), "-frames:v", "1",
             "-vf", "scale=min(1280\\,iw):-2", "-q:v", "3", str(temp_destination)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120, check=False,
        )
    except subprocess.TimeoutExpired as missing:
        temp_destination.unlink(missing_ok=True)
        raise RuntimeError("ffmpeg keyframe extraction timed out after 120 seconds.") from missing
    if finished.returncode != 0 or not temp_destination.exists():
        temp_destination.unlink(missing_ok=True)
        raise RuntimeError(f"ffmpeg keyframe extraction failed: {(finished.stderr or '').strip()}")


def _interval_points(duration: float, interval: float) -> list[float]:
    points = [min(0.5, duration / 2)]
    position = interval
    while position < duration:
        points.append(round(position, 3))
        position += interval
    if duration > 1.5:
        points.append(round(max(0.0, duration - 0.5), 3))
    return sorted(set(points))


def _merge_scene_points(interval_points: list[float], scene_points: list[float], duration: float) -> list[dict]:
    candidates = sorted(
        [(point, "interval") for point in interval_points] + [(point, "scene") for point in scene_points]
    )
    merged: list[dict] = []
    for point, kind in candidates:
        if point < 0 or point >= duration:
            continue
        if merged and abs(merged[-1]["seconds"] - point) < 0.75:
            if kind not in merged[-1]["reason"]:
                merged[-1]["reason"] += f"+{kind}"
            continue
        merged.append({"seconds": point, "reason": kind})
    return merged


def _thin(points: list[dict], maximum: int) -> list[dict]:
    if len(points) <= maximum:
        return points
    if maximum == 1:
        return [points[len(points) // 2]]
    slots = {round(index * (len(points) - 1) / (maximum - 1)) for index in range(maximum)}
    return [point for index, point in enumerate(points) if index in slots]


def _try_nearby(video_path: Path, point: dict, delta: float, duration: float,
                destination: Path, frames_dir: Path, original_quality: dict):
    best_quality = original_quality
    best_seconds = point["seconds"]
    replacing: Path | None = None
    for candidate_seconds in (point["seconds"] - delta, point["seconds"] + delta):
        if candidate_seconds <= 0.05 or candidate_seconds >= max(0.1, duration - 0.05):
            continue
        trial = frames_dir / f".trial-{uuid.uuid4().hex}.jpg"
        try:
            extract_frame(video_path, candidate_seconds, trial)
            trial_quality = score_image(trial)
        except (RuntimeError, OSError):
            trial.unlink(missing_ok=True)
            continue
        if trial_quality and trial_quality["score"] > best_quality["score"] + 0.05:
            if replacing is not None:
                replacing.unlink(missing_ok=True)
            best_quality = trial_quality
            best_seconds = candidate_seconds
            replacing = trial
        else:
            trial.unlink(missing_ok=True)
    if replacing is not None:
        replacing.replace(destination)
        return best_quality, best_seconds
    return None


def sample_frames(video_path: Path, output_dir: Path, *, interval_seconds: float = 10.0,
                  max_frames: int = 24, scene_threshold: float = 0.32) -> tuple[list[dict], dict]:
    if interval_seconds <= 0 or max_frames <= 0:
        raise RuntimeError("Vision frame interval and max frames must be greater than zero.")
    duration = probe_duration(video_path)
    interval_points = _interval_points(duration, interval_seconds)
    scene_points = detect_scene_timestamps(video_path, scene_threshold=scene_threshold)
    candidates = _merge_scene_points(interval_points, scene_points, duration)
    selected = _thin(candidates, max_frames)
    frames_dir = Path(output_dir) / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    frames: list[dict] = []
    refined = 0
    for index, point in enumerate(selected, start=1):
        seconds = point["seconds"]
        timestamp_ms = int(round(seconds * 1000))
        destination = frames_dir / f"kf-{index:04d}-{timestamp_ms:010d}.jpg"
        extract_frame(video_path, seconds, destination)
        quality = score_image(destination)
        was_refined = False
        if quality is not None and quality["score"] < LOW_QUALITY_SCORE:
            better = _try_nearby(
                video_path, point, min(2.0, max(0.5, interval_seconds / 3.0)),
                duration, destination, frames_dir, quality,
            )
            if better is not None:
                quality, seconds = better
                was_refined = True
                refined += 1
                new_ms = int(round(seconds * 1000))
                renamed = frames_dir / f"kf-{index:04d}-{new_ms:010d}.jpg"
                if renamed != destination:
                    destination.replace(renamed)
                    destination = renamed
                timestamp_ms = new_ms
        frames.append({
            "id": f"kf-{index:04d}", "index": index, "timestamp_ms": timestamp_ms,
            "timestamp_seconds": round(seconds, 3), "path": str(destination),
            "sampling_reason": point["reason"], "quality": quality,
            "refined_for_quality": was_refined,
        })
    report = {
        "duration_seconds": duration, "interval_seconds": interval_seconds,
        "scene_threshold": scene_threshold, "interval_candidates": len(interval_points),
        "scene_candidates": len(scene_points), "scene_timestamps": scene_points,
        "selected_frames": len(frames), "max_frames": max_frames,
        "quality_refined_frames": refined,
    }
    return frames, report

#!/usr/bin/env python3
"""CLI composition root for local media preprocessing."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

from asr import run_asr
from artifact_metadata import redact_error_text, sanitize_metadata_tree
from media_probe import probe_video
from providers import detect_local_provider, detect_provider
from subtitles import import_subtitle_file, use_platform_subtitles
from text_renderer import render_multimodal_transcript
from vision.frame_sampler import sample_frames


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download or open a video, transcribe speech locally, extract keyframes, and write a local Markdown handoff."
    )
    parser.add_argument("source", nargs="?", help="Video URL or local video file path.")
    parser.add_argument("--doctor", action="store_true", help="Print environment readiness as JSON and exit.")
    parser.add_argument("--download-quality", choices=("1080p", "720p", "480p", "best"), default="1080p",
                        help="Prefer this exact quality; fall back to the best available. Default: 1080p.")
    parser.add_argument("--no-platform-subtitles", action="store_true",
                        help="Transcribe audio even when usable platform captions exist.")
    parser.add_argument("--subtitle-file", default=None,
                        help="User-supplied timed SRT, VTT or ASS file; used by --asr auto before platform captions.")
    parser.add_argument("--output-dir", default="downloads", help="Root directory for saved artifacts.")
    parser.add_argument("--metadata-only", action="store_true",
                        help="Extract metadata and caption without downloading the media file.")
    parser.add_argument("--force-redownload", action="store_true",
                        help="Download platform media again even when a validated local file exists.")
    parser.add_argument("--ratio", help="Optional platform-specific quality preference.")
    parser.add_argument("--no-yt-dlp-fallback", action="store_true",
                        help="Disable yt-dlp fallback for providers that support it.")
    parser.add_argument("--local-caption", default=None, help="Optional caption/title for a local video file.")
    parser.add_argument("--local-author", default=None, help="Optional author for a local video file.")
    parser.add_argument("--asr", choices=("auto", "faster-whisper", "whisper", "none"), default="auto",
                        help="Local speech backend. auto prefers faster-whisper, then whisper CLI. Default: auto.")
    parser.add_argument("--asr-model", default=None,
                        help="Local ASR model. Defaults: small for faster-whisper, base for whisper CLI.")
    parser.add_argument("--asr-language", default="auto", help="Language name or code. Default: auto.")
    parser.add_argument("--asr-prompt", default=None, help="Initial prompt for the local speech backend.")
    parser.add_argument("--asr-max-seconds", type=float, default=None,
                        help="Optional debug limit: transcribe only the first N seconds.")
    parser.add_argument("--no-frames", action="store_true",
                        help="Skip keyframe extraction. By default keyframes are extracted locally.")
    parser.add_argument("--frame-interval", type=float, default=10.0,
                        help="Fallback keyframe interval in seconds. Default: 10.")
    parser.add_argument("--max-frames", type=int, default=24,
                        help="Maximum keyframes to keep. Default: 24.")
    parser.add_argument("--scene-threshold", type=float, default=0.32,
                        help="ffmpeg scene-change threshold from 0.05 to 0.95. Default: 0.32.")
    parser.add_argument("--force-reprocess", action="store_true",
                        help="Ignore ASR result caches for this run.")
    return parser


def _caption_text(result: dict) -> str:
    caption = str(result.get("post_caption") or result.get("caption") or "").strip()
    if caption:
        return caption
    for key in ("post_caption_path", "caption_path"):
        value = result.get(key)
        if value:
            try:
                return Path(value).read_text(encoding="utf-8").strip()
            except OSError:
                return ""
    return ""


def _merge_metadata_processing(metadata_path, asr_result, frames_result, multimodal_transcript_path,
                               media_probe, status=None):
    if not metadata_path:
        return
    path = Path(metadata_path)
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    data["asr"] = asr_result
    data["frames"] = frames_result
    data.pop("vision", None)
    if status is not None:
        data["status"] = status
    data["multimodal_transcript_path"] = multimodal_transcript_path
    if media_probe:
        data["media_probe"] = media_probe
        data["video"] = {**(data.get("video") or {}), **media_probe}
    data = sanitize_metadata_tree(data, artifact_root=path.parent)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    run_started = time.monotonic()
    timings = {}

    def progress(message):
        print(f"[{time.monotonic() - run_started:.1f}s] {message}", file=sys.stderr, flush=True)

    args = build_parser().parse_args(argv)
    if args.doctor:
        from doctor import main as doctor_main
        return doctor_main()
    if not args.source:
        print("A video URL or local file path is required unless --doctor is used.", file=sys.stderr)
        return 2
    if (not math.isfinite(args.frame_interval) or args.frame_interval <= 0 or args.max_frames < 1
            or not 0.05 <= args.scene_threshold <= 0.95):
        print("Invalid frame limits: interval > 0, max frames >= 1, scene threshold 0.05–0.95.", file=sys.stderr)
        return 2
    if args.subtitle_file and not Path(args.subtitle_file).expanduser().is_file():
        print(f"Subtitle file does not exist: {args.subtitle_file}", file=sys.stderr)
        return 2
    output_root = Path(args.output_dir).expanduser().resolve()
    provider = detect_local_provider(args.source) or detect_provider(args.source)
    if provider is None:
        print("No supported provider recognized for this URL.", file=sys.stderr)
        return 2
    progress(f"下载与字幕检查：优先 {args.download_quality}")
    stage_started = time.monotonic()
    try:
        result = provider.fetch(
            args.source, output_root, metadata_only=args.metadata_only,
            force_download=args.force_redownload, ratio=args.ratio, download_quality=args.download_quality,
            prefer_subtitles=not args.no_platform_subtitles and args.asr == "auto",
            asr_language=args.asr_language, allow_yt_dlp_fallback=not args.no_yt_dlp_fallback,
            local_caption=args.local_caption, local_author=args.local_author,
        )
    except (RuntimeError, OSError, ValueError) as error:
        print(f"Download/acquire stage failed: {redact_error_text(str(error))}", file=sys.stderr)
        return 1
    timings["download_and_subtitles_seconds"] = round(time.monotonic() - stage_started, 3)
    media_probe = None
    if not args.metadata_only and result.get("video_path"):
        try:
            media_probe = probe_video(Path(result["video_path"]))
        except (RuntimeError, OSError, ValueError) as error:
            print(f"Media validation failed: {redact_error_text(str(error))}", file=sys.stderr)
            return 1
        result["media_probe"] = media_probe
        result["duration_seconds"] = media_probe.get("duration_seconds")
        result["resolution"] = media_probe.get("resolution")
    if args.subtitle_file and not args.metadata_only and args.asr == "auto":
        try:
            result["platform_subtitles"] = import_subtitle_file(Path(args.subtitle_file), Path(result["output_dir"]))
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Subtitle file could not be used: {error}", file=sys.stderr)
            return 2
    asr_result = {"status": "skipped", "backend": "none"}
    stage_started = time.monotonic()
    if not args.metadata_only and args.asr != "none" and result.get("video_path"):
        subtitle = result.get("platform_subtitles") or {}
        if args.asr == "auto" and subtitle.get("status") == "done" and not args.no_platform_subtitles:
            asr_result = use_platform_subtitles(Path(subtitle["path"]), Path(result["output_dir"]))
            progress("已复用平台字幕及其时间戳")
        else:
            asr_result = run_asr(
                Path(result["video_path"]), Path(result["output_dir"]),
                backend=args.asr, model=args.asr_model, language=args.asr_language,
                prompt=args.asr_prompt, max_seconds=args.asr_max_seconds,
                force=args.force_reprocess, progress=progress,
            )
        result["audio_path"] = asr_result.get("audio_path")
        result["transcript_path"] = asr_result.get("transcript_path")
    result["asr"] = asr_result
    timings["speech_seconds"] = round(time.monotonic() - stage_started, 3)
    progress(f"语音阶段 {asr_result['status']}，耗时 {timings['speech_seconds']}秒")
    stage_started = time.monotonic()
    frames_result = {"status": "skipped", "backend": "none", "frame_count": 0}
    if not args.metadata_only and not args.no_frames and result.get("video_path"):
        try:
            frames, sampling = sample_frames(
                Path(result["video_path"]), Path(result["output_dir"]),
                interval_seconds=args.frame_interval, max_frames=args.max_frames,
                scene_threshold=args.scene_threshold,
            )
            frames_path = Path(result["output_dir"]) / "frames.jsonl"
            portable = []
            for frame in frames:
                item = dict(frame)
                path = Path(str(frame["path"]))
                try:
                    item["path"] = path.resolve().relative_to(Path(result["output_dir"]).resolve()).as_posix()
                except (OSError, ValueError):
                    item["path"] = path.name
                portable.append(item)
            frames_path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in portable), encoding="utf-8")
            frames_result = {
                "status": "done", "backend": "ffmpeg", "mode": "keyframes", "frame_count": len(frames),
                "frames_path": str(frames_path), "sampling": sampling, "errors": [],
            }
            progress(f"关键帧完成：{len(frames)} 张")
        except (RuntimeError, OSError, ValueError) as error:
            frames_result = {"status": "failed", "backend": "ffmpeg", "mode": "keyframes",
                             "frame_count": 0, "error": str(error), "errors": []}
            progress(f"关键帧失败：{error}")
    result["frames"] = frames_result
    timings["frames_seconds"] = round(time.monotonic() - stage_started, 3)
    requested = [] if args.metadata_only else [
        stage for enabled, stage in (
            (args.asr != "none", asr_result),
            (not args.no_frames, frames_result),
        ) if enabled
    ]
    statuses = [stage.get("status") for stage in requested]
    result["status"] = (
        "failed" if "failed" in statuses else
        "partial" if any(state in ("partial", "pending") for state in statuses) else
        "skipped" if "skipped" in statuses else "done"
    )
    result["timings"] = timings
    if not args.metadata_only and result.get("video_path"):
        transcript_path = render_multimodal_transcript(
            result, Path(result["output_dir"]), asr_result=asr_result, frames_result=frames_result,
        )
        result["multimodal_transcript_path"] = str(transcript_path)
    _merge_metadata_processing(
        result.get("metadata_path"), asr_result, frames_result,
        result.get("multimodal_transcript_path"), media_probe, result["status"],
    )
    timings["total_seconds"] = round(time.monotonic() - run_started, 3)
    timing_path = Path(result["output_dir"]) / "timings.json"
    if timing_path.parent.is_dir():
        timing_path.write_text(json.dumps({
            "wall_clock": timings, "status": result["status"],
            "target_seconds": 600, "within_target": result["status"] == "done" and timings["total_seconds"] <= 600,
        }, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] == "failed":
        return 1
    if result["status"] == "partial":
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

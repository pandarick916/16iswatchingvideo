#!/usr/bin/env python3
"""CLI composition root for 16iswatchingvideo."""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from asr import run_asr
from asr_config import choose_missing_key_backend, load_saved_environment
from artifact_metadata import redact_error_text, sanitize_metadata_tree
from media_probe import probe_video
from providers import detect_local_provider, detect_provider
from subtitles import import_subtitle_file, use_platform_subtitles
from text_renderer import render_multimodal_transcript
from vision import run_vision
from vision.frame_sampler import detect_scene_timestamps
from vision.interaction import VisionInteractionError, choose_vision_mode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Download or open a video, transcribe speech, recover visual evidence, and emit a timestamped Markdown handoff."
    )
    parser.add_argument("source", nargs="?", help="Video URL or local video file path.")
    parser.add_argument("--doctor", action="store_true", help="Print environment readiness as JSON and exit.")
    parser.add_argument("--download-quality", choices=("1080p", "720p", "480p", "best"), default="1080p",
                        help="Prefer this exact quality; fall back to the best available. Default: 1080p.")
    parser.add_argument("--no-platform-subtitles", action="store_true",
                        help="Transcribe audio even when usable platform captions exist.")
    parser.add_argument("--subtitle-file", default=None,
                        help="User-supplied timed SRT, VTT or ASS file; used by --asr auto before platform captions.")
    parser.add_argument("--allow-local-asr-fallback", action="store_true",
                        help="Allow auto ASR to fall back to local faster-whisper or whisper CLI.")
    parser.add_argument("--asr-chunk-seconds", type=float, default=60, help="Cloud ASR chunk duration. Default: 60.")
    parser.add_argument("--asr-concurrency", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--vision-thinking", choices=("disabled", "auto", "enabled"), default="disabled",
                        help="Doubao reasoning mode for selection/native video; LongCat ignores it.")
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
    parser.add_argument("--asr", choices=("auto", "siliconflow", "faster-whisper", "whisper", "none"), default="auto",
                        help="Audio transcription backend. Default: auto.")
    parser.add_argument("--asr-model", default=None,
                        help="ASR model name. Defaults: small for faster-whisper, base for whisper CLI, "
                             "FunAudioLLM/SenseVoiceSmall for SiliconFlow.")
    parser.add_argument("--asr-language", default="auto", help="Language name or code. Default: auto.")
    parser.add_argument("--asr-prompt", default=None, help="Initial prompt for the speech backend.")
    parser.add_argument("--asr-max-seconds", type=float, default=None,
                        help="Optional debug limit: transcribe only the first N seconds.")
    parser.add_argument("--vision", choices=("auto", "doubao", "longcat", "none"), default="auto",
                        help="Visual understanding backend. Default: auto.")
    parser.add_argument("--vision-mode", choices=("keyframes", "full-video", "agent-clips"), default=None,
                        help="Visual extraction strategy. Interactive runs show a menu when omitted.")
    parser.add_argument("--vision-plan-only", action="store_true",
                        help="Prepare local visual artifacts and print the upload plan without visual requests.")
    parser.add_argument("--confirm-cloud-upload", action="store_true",
                        help="Explicitly authorize the planned cloud upload in non-interactive runs.")
    parser.add_argument("--confirm-public-upload", action="store_true",
                        help="Separately authorize temporary public hosting (Uguu) for LongCat video input.")
    parser.add_argument("--vision-model", default=None, help="Keyframe and Agent-selection model.")
    parser.add_argument("--vision-video-model", default=None, help="Native-video analysis model.")
    parser.add_argument("--vision-video-fps", type=float, default=0.5,
                        help="Doubao Files API preprocessing sample rate, 0.2–5. Default: 0.5.")
    parser.add_argument("--profile", choices=("knowledge", "tech", "vlog", "mv", "short-video"), default="knowledge",
                        help="Visual observation profile. Default: knowledge.")
    parser.add_argument("--vision-frame-interval", type=float, default=10.0,
                        help="Fallback keyframe interval in seconds. Default: 10.")
    parser.add_argument("--vision-max-frames", type=int, default=24,
                        help="Maximum keyframes sent to the visual model. Default: 24.")
    parser.add_argument("--vision-scene-threshold", type=float, default=0.32,
                        help="ffmpeg scene-change threshold from 0.05 to 0.95. Default: 0.32.")
    parser.add_argument("--vision-batch-size", type=int, default=4,
                        help="Keyframes per visual-model request. Default: 4.")
    parser.add_argument("--vision-prompt", default=None, help="Optional extra visual-analysis instruction.")
    parser.add_argument("--vision-max-clips", type=int, default=8,
                        help="Maximum Agent candidate intervals before chunking. Default: 8.")
    parser.add_argument("--vision-max-clip-seconds", type=float, default=600.0,
                        help="Maximum video chunk duration for full-video and agent-clips. Default: 600.")
    parser.add_argument("--vision-max-total-clip-seconds", type=float, default=0.0,
                        help="Optional total Agent-selection budget. Default: 0.")
    parser.add_argument("--vision-concurrency", type=int, choices=range(1, 5), default=4, metavar="1-4",
                        help="Concurrent native-video chunks. Default: 4.")
    parser.add_argument("--vision-clip-padding-seconds", type=float, default=2.0,
                        help="Context padding added around Agent-selected ranges. Default: 2.")
    parser.add_argument("--force-reprocess", action="store_true",
                        help="Ignore ASR, selection and native-video result caches for this run.")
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


def _merge_metadata_processing(metadata_path, asr_result, vision_result, multimodal_transcript_path,
                               media_probe, status=None):
    if not metadata_path:
        return
    path = Path(metadata_path)
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    data["asr"] = asr_result
    data["vision"] = vision_result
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
    try:
        load_saved_environment()
    except (OSError, RuntimeError, ValueError) as error:
        print(f"ASR credential configuration could not be loaded: {type(error).__name__}", file=sys.stderr)
        return 2
    if (not math.isfinite(args.vision_max_clip_seconds) or args.vision_max_clip_seconds < 4
            or not math.isfinite(args.vision_max_total_clip_seconds) or args.vision_max_total_clip_seconds < 0
            or not 0.2 <= args.vision_video_fps <= 5 or args.vision_max_clips < 1
            or not math.isfinite(args.asr_chunk_seconds) or args.asr_chunk_seconds < 10):
        print("Invalid visual limits: chunk >=4s, total >=0, candidates >=1, fps 0.2–5.", file=sys.stderr)
        return 2
    if args.subtitle_file and not Path(args.subtitle_file).expanduser().is_file():
        print(f"Subtitle file does not exist: {args.subtitle_file}", file=sys.stderr)
        return 2
    output_root = Path(args.output_dir).expanduser().resolve()
    provider = detect_local_provider(args.source) or detect_provider(args.source)
    if provider is None:
        print("No supported provider recognized for this URL.", file=sys.stderr)
        return 2
    vision_mode = args.vision_mode
    if not args.metadata_only and args.vision != "none":
        try:
            vision_mode = choose_vision_mode(args.vision_mode)
        except VisionInteractionError as error:
            print(str(error), file=sys.stderr)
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
    scene_times = None
    scene_future = None
    scene_pool = ThreadPoolExecutor(max_workers=1)
    if not args.metadata_only and args.vision != "none" and vision_mode == "agent-clips" and result.get("video_path"):
        def scan_scenes():
            began = time.monotonic()
            values = detect_scene_timestamps(
                Path(result["video_path"]), scene_threshold=args.vision_scene_threshold,
                cache_dir=Path(result["output_dir"]) / "vision" / "scene-cache", force=args.force_reprocess,
            )
            timings["scene_scan_seconds"] = round(time.monotonic() - began, 3)
            return values
        scene_future = scene_pool.submit(scan_scenes)
    stage_started = time.monotonic()
    if not args.metadata_only and args.asr != "none" and result.get("video_path"):
        subtitle = result.get("platform_subtitles") or {}
        if args.asr == "auto" and subtitle.get("status") == "done" and not args.no_platform_subtitles:
            asr_result = use_platform_subtitles(Path(subtitle["path"]), Path(result["output_dir"]))
            progress("已复用平台字幕及其时间戳")
        else:
            asr_result = run_asr(
                Path(result["video_path"]), Path(result["output_dir"]),
                backend=args.asr, model=args.asr_model, language=args.asr_language, prompt=args.asr_prompt,
                max_seconds=args.asr_max_seconds, force=args.force_reprocess,
                chunk_seconds=args.asr_chunk_seconds, concurrency=args.asr_concurrency,
                allow_local_fallback=args.allow_local_asr_fallback, progress=progress,
            )
            if asr_result.get("action_required") == "choose_asr_backend":
                selected = choose_missing_key_backend()
                if selected:
                    asr_result = run_asr(
                        Path(result["video_path"]), Path(result["output_dir"]),
                        backend=selected, model=args.asr_model, language=args.asr_language,
                        prompt=args.asr_prompt, max_seconds=args.asr_max_seconds,
                        force=args.force_reprocess, chunk_seconds=args.asr_chunk_seconds,
                        concurrency=args.asr_concurrency, allow_local_fallback=False, progress=progress,
                    )
        result["audio_path"] = asr_result.get("audio_path")
        result["transcript_path"] = asr_result.get("transcript_path")
    result["asr"] = asr_result
    timings["speech_seconds"] = round(time.monotonic() - stage_started, 3)
    progress(f"语音阶段 {asr_result['status']}，耗时 {timings['speech_seconds']}秒")
    try:
        if scene_future:
            scene_times = scene_future.result()
    except (RuntimeError, OSError) as error:
        scene_times = []
        result["scene_warning"] = str(error)
    finally:
        scene_pool.shutdown(wait=True)
    stage_started = time.monotonic()
    vision_result = {"status": "skipped", "backend": "none", "frame_count": 0}
    agent_waits_for_asr = (
        vision_mode == "agent-clips" and args.asr != "none" and asr_result.get("status") != "done"
    )
    if asr_result.get("action_required") or agent_waits_for_asr:
        if args.vision != "none":
            reason = ("等待用户选择语音识别渠道" if asr_result.get("action_required")
                      else "Agent 模式等待完整 ASR；恢复语音阶段后再选段")
            vision_result = {"status": "pending", "backend": args.vision, "mode": vision_mode,
                             "blocked_by": "asr", "error": f"{reason}，未发起视觉模型请求。", "frame_count": 0}
    elif not args.metadata_only and args.vision != "none" and result.get("video_path"):
        try:
            vision_result = run_vision(
                Path(result["video_path"]), Path(result["output_dir"]),
                backend=args.vision, mode=vision_mode or "keyframes",
                model=args.vision_model, video_model=args.vision_video_model,
                profile=args.profile, interval_seconds=args.vision_frame_interval,
                max_frames=args.vision_max_frames, scene_threshold=args.vision_scene_threshold,
                batch_size=args.vision_batch_size, prompt=args.vision_prompt,
                video_fps=args.vision_video_fps, duration_seconds=result.get("duration_seconds"),
                transcript_segments_path=asr_result.get("segments_path"), caption=_caption_text(result),
                max_clips=args.vision_max_clips, max_clip_seconds=args.vision_max_clip_seconds,
                max_total_clip_seconds=args.vision_max_total_clip_seconds,
                clip_padding_seconds=args.vision_clip_padding_seconds,
                video_concurrency=args.vision_concurrency, upload_confirmed=args.confirm_cloud_upload,
                public_confirmed=args.confirm_public_upload, plan_only=args.vision_plan_only,
                force=args.force_reprocess, thinking=args.vision_thinking,
                precomputed_scene_times=scene_times,
            )
        except VisionInteractionError as error:
            print(str(error), file=sys.stderr)
            return 2
    result["vision"] = vision_result
    timings["vision_seconds"] = round(time.monotonic() - stage_started, 3)
    timings["total_seconds"] = round(time.monotonic() - run_started, 3)
    requested = [] if args.metadata_only else [
        stage for enabled, stage in ((args.asr != "none", asr_result), (args.vision != "none", vision_result)) if enabled
    ]
    states = [stage.get("status") for stage in requested]
    result["status"] = (
        "failed" if "failed" in states else
        "partial" if any(state in ("partial", "pending") for state in states) else
        "planned" if "planned" in states else
        "skipped" if "skipped" in states else "done"
    )
    result["timings"] = timings
    if not args.metadata_only and result.get("video_path"):
        transcript_path = render_multimodal_transcript(
            result, Path(result["output_dir"]), asr_result=asr_result, vision_result=vision_result,
        )
        result["multimodal_transcript_path"] = str(transcript_path)
    _merge_metadata_processing(
        result.get("metadata_path"), asr_result, vision_result,
        result.get("multimodal_transcript_path"), media_probe, result["status"],
    )
    timings["total_seconds"] = round(time.monotonic() - run_started, 3)
    timing_path = Path(result["output_dir"]) / "timings.json"
    if timing_path.parent.is_dir():
        timing_path.write_text(json.dumps({
            "wall_clock": timings, "vision_stages": vision_result.get("timings", {}),
            "status": result["status"], "target_seconds": 600,
            "within_target": result["status"] == "done" and timings["total_seconds"] <= 600,
        }, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] == "failed":
        return 1
    if result["status"] == "partial":
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

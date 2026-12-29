"""Cloud speech chunking with honest chunk-level time ranges."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from time import monotonic, sleep

from retry_utils import backoff_seconds

_SILENCE_END = re.compile(r"silence_end:\s*([0-9.]+)")


def chunk_ranges(duration: float, chunk_seconds: float, silences: list[float]) -> list[tuple[float, float]]:
    """Split [0, duration] with boundaries nudged toward nearby silence."""
    cursor = 0.0
    cuts = [cursor]
    while duration - cursor > chunk_seconds + 5:
        target = cursor + chunk_seconds
        nearby = [point for point in silences if cursor + 10 < point <= target + 5 and abs(point - target) <= 5]
        boundary = min(nearby, key=lambda point: abs(point - target)) if nearby else target
        cuts.append(boundary)
        cursor = boundary
    cuts.append(duration)
    return list(zip(cuts, cuts[1:]))


def transcribe_chunks(audio: Path, transcript: Path, raw: Path, *, model: str,
                      chunk_seconds: float = 60, concurrency: int = 4,
                      force: bool = False, progress=None) -> None:
    from asr import _run, transcribe_with_siliconflow
    from vision.cache import read_result, result_path, source_fingerprint, write_result
    from vision.frame_sampler import probe_duration

    audio = Path(audio)
    transcript = Path(transcript)
    raw = Path(raw)
    duration = probe_duration(audio)
    if not math.isfinite(chunk_seconds) or chunk_seconds < 10 or not 1 <= concurrency <= 4:
        raise RuntimeError("Cloud ASR chunk must be >=10 seconds; concurrency must be 1–4.")
    work = raw.parent / "asr-chunks"
    work.mkdir(parents=True, exist_ok=True)
    source = source_fingerprint(audio)
    silences: list[float] = []
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            detected = subprocess.run(
                [ffmpeg, "-hide_banner", "-i", str(audio), "-af",
                 "silencedetect=noise=-35dB:d=0.25", "-f", "null", "-"],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=60, check=False,
            )
            if detected.returncode == 0:
                silences = [float(value) for value in _SILENCE_END.findall(detected.stderr)]
            elif progress:
                progress("ASR 静音检测失败，按连续等长音频块处理，不丢弃内容")
        except subprocess.TimeoutExpired:
            if progress:
                progress("ASR 静音检测超时，按连续等长音频块处理，不丢弃内容")
    ranges = chunk_ranges(duration, chunk_seconds, silences)

    def one(index: int, start: float, end: float) -> dict:
        began = monotonic()
        checkpoint = result_path(work, {"source": source, "model": model, "start": start, "end": end, "schema": 1})
        cached = read_result(checkpoint) if not force else None
        if cached and isinstance(cached.get("text"), str):
            if progress:
                progress(f"ASR [{index + 1}/{len(ranges)}] 复用已转写音频块")
            return cached
        clip = work / f"{index:04d}.mp3"
        text_path = work / f"{index:04d}.txt"
        json_path = work / f"{index:04d}.raw.json"
        _run([ffmpeg or "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
              "-ss", str(start), "-i", str(audio), "-t", str(end - start),
              "-ac", "1", "-ar", "16000", "-b:a", "64k", str(clip)], "ASR chunk extraction failed")
        for attempt in range(3):
            try:
                transcribe_with_siliconflow(clip, text_path, json_path, model=model, timeout=120)
                break
            except RuntimeError as error:
                text_error = str(error)
                retryable = any(f"HTTP {status}" in text_error for status in (429, 500, 502, 503, 504, 408))
                if attempt == 2 or not retryable:
                    raise
                sleep(backoff_seconds(attempt))
        data = json.loads(json_path.read_text(encoding="utf-8"))
        record = {"start": start, "end": end, "text": data["text"],
                  "timestamp_precision": "chunk", "seconds": round(monotonic() - began, 3)}
        write_result(checkpoint, record)
        if progress:
            progress(f"ASR [{index + 1}/{len(ranges)}] 完成 {start:g}–{end:g}秒")
        return record

    records: list[dict] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(concurrency, len(ranges))) as pool:
        futures = {pool.submit(one, index, start, end): index for index, (start, end) in enumerate(ranges)}
        for future in as_completed(futures):
            try:
                records.append(future.result())
            except (RuntimeError, OSError, ValueError) as error:
                index = futures[future] + 1
                errors.append(f"chunk {index}: {error}")
                if progress:
                    progress(f"ASR [{index}/{len(ranges)}] 失败：{error}；其余片段继续，重跑将复用成功缓存")
    records.sort(key=lambda record: record["start"])
    data = {
        "text": "\n".join(record["text"] for record in records), "segments": records,
        "model": model, "timestamp_precision": "chunk", "errors": errors,
    }
    raw.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    transcript.write_text(data["text"] + "\n", encoding="utf-8")
    if errors:
        raise RuntimeError("Incomplete cloud ASR; successful chunks cached. " + "; ".join(errors))

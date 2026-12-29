"""Speech acquisition with cacheable local and cloud backends."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import socket
import subprocess
import tempfile
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SILICONFLOW_TRANSCRIPTION_URL = "https://api.siliconflow.cn/v1/audio/transcriptions"
SILICONFLOW_DEFAULT_MODEL = "FunAudioLLM/SenseVoiceSmall"
_WHISPER_MODELS = {
    "tiny", "tiny.en", "base", "base.en", "small", "small.en",
    "medium", "medium.en", "large", "large-v1", "large-v2", "large-v3", "turbo",
}


def _local_whisper() -> str | None:
    return shutil.which("whisper")


def _has_faster_whisper() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


def _preferred_local_backend() -> str | None:
    if _has_faster_whisper():
        return "faster-whisper"
    return "whisper" if _local_whisper() else None


def _local_backend_available() -> bool:
    return _preferred_local_backend() is not None


def _select_backend(backend: str) -> str | None:
    if backend == "siliconflow":
        if not os.environ.get("SILICONFLOW_API_KEY"):
            raise RuntimeError("ASR backend 'siliconflow' requested but SILICONFLOW_API_KEY is not set.")
        return "siliconflow"
    if backend == "whisper":
        if not _local_whisper():
            raise RuntimeError("ASR backend 'whisper' requested but whisper CLI was not found.")
        return "whisper"
    if backend == "faster-whisper":
        if not _has_faster_whisper():
            raise RuntimeError("ASR backend 'faster-whisper' requested but the package is not installed.")
        return "faster-whisper"
    if backend == "auto":
        if os.environ.get("SILICONFLOW_API_KEY"):
            return "siliconflow"
        return _preferred_local_backend()
    raise RuntimeError(f"Unsupported ASR backend: {backend}")


def _resolve_model(backend: str, model):
    if backend == "faster-whisper":
        return "small" if model in {None, "auto", ""} else model
    if backend == "siliconflow":
        return SILICONFLOW_DEFAULT_MODEL if model in {None, "auto", "base", ""} else model
    if backend == "whisper":
        return "base" if model in {None, "auto", ""} or "/" in str(model) else model
    return model


def default_prompt_for(language: str | None) -> str | None:
    if (language or "").lower() in {"chinese", "zh", "mandarin"}:
        return "请使用简体中文转写，不要使用繁体中文。保留专有名词、英文缩写和产品名称。"
    return None


def _seconds_to_ms(value):
    try:
        return int(round(float(value) * 1000))
    except (TypeError, ValueError, OverflowError):
        return None


def _normalize_words(value) -> list[dict]:
    if not isinstance(value, list):
        return []
    words = []
    for item in value:
        if not isinstance(item, dict):
            continue
        text = str(item.get("word") or "").strip()
        if not text:
            continue
        probability = item.get("probability")
        words.append({
            "word": text,
            "start_ms": _seconds_to_ms(item.get("start")),
            "end_ms": _seconds_to_ms(item.get("end")),
            "probability": round(float(probability), 4)
            if isinstance(probability, (int, float)) and not isinstance(probability, bool) else None,
        })
    return words


def _write_normalized_segments(raw_json_path: Path, transcript_path: Path, segments_path: Path, backend: str) -> None:
    try:
        payload = json.loads(Path(raw_json_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        payload = {}
    records = []
    raw_segments = payload.get("segments") if isinstance(payload, dict) else None
    if isinstance(raw_segments, list):
        for index, item in enumerate(raw_segments, start=1):
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if not text:
                continue
            start = _seconds_to_ms(item.get("start"))
            end = _seconds_to_ms(item.get("end"))
            record = {
                "id": f"asr-{index:04d}",
                "start_ms": start,
                "end_ms": end,
                "speaker": item.get("speaker"),
                "text": text,
                "confidence": item.get("confidence"),
                "backend": backend,
                "timestamp_precision": item.get("timestamp_precision")
                or ("segment" if start is not None and end is not None else "document"),
            }
            words = _normalize_words(item.get("words"))
            if words:
                record["words"] = words
            records.append(record)
    if not records:
        transcript = Path(transcript_path).read_text(encoding="utf-8").strip()
        if transcript:
            records.append({
                "id": "asr-0001", "start_ms": None, "end_ms": None, "speaker": None,
                "text": transcript, "confidence": None, "backend": backend,
                "timestamp_precision": "document",
            })
    Path(segments_path).write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )


def _run(command: list[str], error_message: str, *, timeout: int = 600) -> None:
    try:
        finished = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout, check=False,
        )
    except subprocess.TimeoutExpired as missing:
        raise RuntimeError(f"{error_message}: timed out after {timeout} seconds") from missing
    if finished.returncode != 0:
        raise RuntimeError(f"{error_message}: {(finished.stderr or finished.stdout or '').strip()}")


def extract_audio(video_path: Path, audio_path: Path, *, max_seconds: float | None = None) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for audio extraction but was not found on PATH.")
    command = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(video_path),
               "-vn", "-ac", "1", "-ar", "16000", "-b:a", "64k"]
    if audio_path.suffix.lower() == ".mp3":
        command += ["-codec:a", "libmp3lame"]
    if max_seconds is not None:
        command += ["-t", str(max_seconds)]
    command.append(str(audio_path))
    _run(command, "ffmpeg audio extraction failed")


def _multipart_body(*, fields: dict[str, str], file_field: str, file_path: Path, file_content_type: str):
    marker = f"----watch16-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{marker}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        chunks.append(str(value).encode("utf-8"))
        chunks.append(b"\r\n")
    chunks.append(f"--{marker}\r\n".encode())
    chunks.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{file_path.name}"\r\n'.encode()
    )
    chunks.append(f"Content-Type: {file_content_type}\r\n\r\n".encode())
    chunks.append(file_path.read_bytes())
    chunks.append(f"\r\n--{marker}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={marker}"


def transcribe_with_siliconflow(audio_path: Path, transcript_path: Path, raw_json_path: Path,
                                *, model: str, timeout: int = 120) -> None:
    key = os.environ.get("SILICONFLOW_API_KEY")
    if not key:
        raise RuntimeError("SILICONFLOW_API_KEY is required for ASR backend 'siliconflow'.")
    body, content_type = _multipart_body(
        fields={"model": model}, file_field="file", file_path=Path(audio_path),
        file_content_type="audio/mpeg",
    )
    request = Request(
        SILICONFLOW_TRANSCRIPTION_URL, data=body, method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": content_type},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body_text = response.read().decode("utf-8", errors="replace")
    except HTTPError as error:
        raise RuntimeError(f"SiliconFlow transcription failed: HTTP {error.code}; provider response body was redacted.") from error
    except URLError as error:
        reason = "timeout" if isinstance(error.reason, (TimeoutError, socket.timeout)) else type(error.reason).__name__
        raise RuntimeError(f"SiliconFlow transcription failed: {reason}") from error
    except (TimeoutError, socket.timeout) as error:
        raise RuntimeError("SiliconFlow transcription failed: timeout") from error
    try:
        payload = json.loads(body_text)
    except ValueError as error:
        raise RuntimeError("SiliconFlow returned a non-JSON response; response body was redacted.") from error
    text = str(payload.get("text") or "").strip()
    if not text:
        raise RuntimeError("SiliconFlow transcription response did not include text.")
    Path(transcript_path).write_text(text + "\n", encoding="utf-8")
    payload["model"] = model
    Path(raw_json_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def transcribe_with_whisper(audio_path: Path, output_dir: Path, transcript_path: Path,
                            whisper_json_path: Path, *, model: str, language: str, prompt: str | None) -> None:
    executable = _local_whisper()
    if not executable:
        raise RuntimeError("whisper CLI was not found on PATH.")
    with tempfile.TemporaryDirectory(dir=str(output_dir)) as temporary:
        command = [executable, str(audio_path), "--model", model, "--output_dir", temporary,
                   "--output_format", "json", "--task", "transcribe", "--fp16", "False",
                   "--verbose", "False"]
        if language and language.lower() != "auto":
            command += ["--language", language]
        initial = prompt or default_prompt_for(language)
        if initial:
            command += ["--initial_prompt", initial]
        _run(command, "whisper transcription failed", timeout=3600)
        produced = Path(temporary) / f"{Path(audio_path).stem}.json"
        if not produced.exists():
            raise RuntimeError("whisper finished but did not produce JSON output.")
        payload = json.loads(produced.read_text(encoding="utf-8"))
        text = str(payload.get("text") or "").strip()
        Path(transcript_path).write_text(text + ("\n" if text else ""), encoding="utf-8")
        payload["prompt"] = initial
        Path(whisper_json_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


_FASTER_LANGUAGE = {
    "chinese": "zh", "mandarin": "zh", "cantonese": "yue", "english": "en",
    "japanese": "ja", "korean": "ko", "french": "fr", "german": "de",
    "spanish": "es", "russian": "ru", "portuguese": "pt", "italian": "it",
    "arabic": "ar", "thai": "th", "vietnamese": "vi", "indonesian": "id",
    "turkish": "tr", "hindi": "hi",
}


def transcribe_with_faster_whisper(audio_path: Path, output_dir: Path, transcript_path: Path,
                                   raw_json_path: Path, *, model: str, language: str,
                                   prompt: str | None) -> dict:
    if not _has_faster_whisper():
        raise RuntimeError("faster-whisper is not installed; install it or choose another ASR backend.")
    from faster_whisper import WhisperModel

    chosen_model = _resolve_model("faster-whisper", model)
    requested_device = os.environ.get("WATCH16_ASR_DEVICE", "auto")
    requested_compute = os.environ.get("WATCH16_ASR_COMPUTE_TYPE", "default")
    cache_root = os.environ.get("WATCH16_ASR_MODEL_DIR") or None
    local_only = os.environ.get("WATCH16_ASR_LOCAL_ONLY", "").lower() in {"1", "true", "yes"}
    spoken = (language or "auto").strip().lower()
    language_code = None if spoken == "auto" else _FASTER_LANGUAGE.get(spoken, spoken)
    initial = prompt or default_prompt_for(language)

    def transcribe_once(device: str, compute: str):
        engine = WhisperModel(
            chosen_model, device=device, compute_type=compute,
            download_root=cache_root, local_files_only=local_only,
        )
        segments, metadata = engine.transcribe(
            str(audio_path), language=language_code, initial_prompt=initial,
            beam_size=5, vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500, "speech_pad_ms": 200},
            condition_on_previous_text=False, word_timestamps=True,
            temperature=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
            compression_ratio_threshold=2.4, no_speech_threshold=0.6,
        )
        records = []
        texts = []
        for segment in segments:
            text = str(getattr(segment, "text", "") or "").strip()
            if not text:
                continue
            texts.append(text)
            words = [
                {"word": getattr(word, "word", ""), "start": getattr(word, "start", None),
                 "end": getattr(word, "end", None), "probability": getattr(word, "probability", None)}
                for word in (getattr(segment, "words", None) or [])
                if str(getattr(word, "word", "") or "").strip()
            ]
            records.append({
                "start": getattr(segment, "start", None), "end": getattr(segment, "end", None),
                "text": text, "avg_logprob": getattr(segment, "avg_logprob", None),
                "no_speech_prob": getattr(segment, "no_speech_prob", None),
                "compression_ratio": getattr(segment, "compression_ratio", None),
                "temperature": getattr(segment, "temperature", None), "words": words,
            })
        return records, texts, metadata

    try:
        records, texts, metadata = transcribe_once(requested_device, requested_compute)
    except Exception as error:
        if requested_device == "auto" and any(word in str(error).lower() for word in ("cublas", "cudnn", "cuda")):
            requested_device, requested_compute = "cpu", "int8"
            records, texts, metadata = transcribe_once(requested_device, requested_compute)
        else:
            raise
    text = "\n".join(texts).strip()
    Path(transcript_path).write_text(text + ("\n" if text else ""), encoding="utf-8")
    payload = {
        "text": text, "segments": records, "backend": "faster-whisper",
        "model": chosen_model, "language": getattr(metadata, "language", language_code),
        "language_probability": getattr(metadata, "language_probability", None),
        "duration": getattr(metadata, "duration", None),
        "duration_after_vad": getattr(metadata, "duration_after_vad", None),
        "prompt": initial,
    }
    Path(raw_json_path).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"device": requested_device, "compute_type": requested_compute}


def _run_asr_once(video_path: Path, output_dir: Path, *, backend: str = "auto", model=None,
                  language: str = "auto", prompt: str | None = None, max_seconds=None,
                  chunk_seconds: float = 0, concurrency: int = 4, force: bool = False, progress=None) -> dict:
    from vision.cache import manifest_matches, source_fingerprint, write_manifest

    selected = _select_backend(backend)
    if selected is None:
        return {"status": "pending", "backend": backend, "audio_path": None,
                "transcript_path": None, "segments_path": None,
                "error": "No ASR backend is available. Set SILICONFLOW_API_KEY, install openai-whisper/faster-whisper, or use --asr none."}
    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    audio_path = folder / ("audio.mp3" if selected == "siliconflow" else "audio.m4a")
    transcript_path = folder / "transcript.txt"
    segments_path = folder / "transcript.segments.jsonl"
    whisper_path = folder / "transcript.whisper.json"
    faster_path = folder / "transcript.faster-whisper.json"
    cloud_path = folder / "transcript.siliconflow.json"
    manifest_path = audio_path.with_suffix(".manifest.json")
    manifest = {"source": source_fingerprint(video_path), "max_seconds": max_seconds,
                "codec": audio_path.suffix, "sample_rate": 16000, "schema": 1}
    if not audio_path.is_file() or not manifest_matches(manifest_path, manifest):
        extract_audio(video_path, audio_path, max_seconds=max_seconds)
        if audio_path.is_file():
            write_manifest(manifest_path, manifest)
    resolved_model = _resolve_model(selected, model)
    try:
        if selected == "siliconflow":
            if chunk_seconds:
                from asr_chunks import transcribe_chunks
                transcribe_chunks(audio_path, transcript_path, cloud_path, model=resolved_model,
                                  chunk_seconds=chunk_seconds, concurrency=concurrency,
                                  force=force, progress=progress)
            else:
                transcribe_with_siliconflow(audio_path, transcript_path, cloud_path, model=resolved_model)
            raw_path = cloud_path
            extra = {}
        elif selected == "whisper":
            transcribe_with_whisper(audio_path, folder, transcript_path, whisper_path,
                                    model=resolved_model, language=language, prompt=prompt)
            raw_path = whisper_path
            extra = {}
        else:
            extra = transcribe_with_faster_whisper(
                audio_path, folder, transcript_path, faster_path, model=resolved_model,
                language=language, prompt=prompt,
            )
            raw_path = faster_path
    except RuntimeError as error:
        return {"status": "failed", "backend": selected, "audio_path": str(audio_path),
                "transcript_path": None, "segments_path": None, "error": str(error)}
    _write_normalized_segments(raw_path, transcript_path, segments_path, selected)
    result = {
        "status": "done", "backend": selected, "model": resolved_model,
        "language": language, "prompt": prompt or default_prompt_for(language),
        "audio_path": str(audio_path), "transcript_path": str(transcript_path),
        "segments_path": str(segments_path), "raw_json_path": str(raw_path),
    }
    if extra:
        result["faster_whisper"] = extra
    return result


def run_asr(video_path: Path, output_dir: Path, *, backend: str = "auto", model=None,
            language: str = "auto", prompt: str | None = None, max_seconds=None,
            force: bool = False, chunk_seconds: float = 0, concurrency: int = 4,
            allow_local_fallback: bool = False, progress=None) -> dict:
    from vision.cache import read_result, result_path, source_fingerprint, write_result

    folder = Path(output_dir)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        identity = {
            "source": source_fingerprint(video_path), "backend": backend, "model": model,
            "language": language, "prompt": prompt or default_prompt_for(language),
            "max_seconds": max_seconds, "cloud_available": bool(os.environ.get("SILICONFLOW_API_KEY")),
            "local_faster_whisper": _has_faster_whisper(), "local_whisper_cli": bool(_local_whisper()),
            "chunk_seconds": chunk_seconds, "allow_local_fallback": allow_local_fallback, "schema": 4,
        }
        checkpoint = result_path(folder / "asr-cache", identity)
        cached = read_result(checkpoint) if not force else None
        if cached:
            artifacts = cached.get("artifacts") or {}
            valid = bool(artifacts) and all(
                Path(path).is_file() and hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
                for path, digest in artifacts.items()
            )
            if valid:
                if progress:
                    progress("ASR：复用已完成文本和时间戳")
                return {**cached["processing"], "reused": True}
        if backend in {"auto", "siliconflow"} and not os.environ.get("SILICONFLOW_API_KEY") and not (
            backend == "auto" and allow_local_fallback
        ):
            choices = ["configure_siliconflow", "local_whisper"]
            if _has_faster_whisper():
                choices.append("local_faster_whisper")
            return {"status": "pending", "backend": "siliconflow",
                    "action_required": "choose_asr_backend", "choices": choices,
                    "error": "SILICONFLOW_API_KEY is missing. Ask the user to provide a SiliconFlow key or explicitly choose local Whisper/faster-whisper."}
        if progress:
            progress(f"ASR：开始 {_select_backend(backend)} 语音识别")
        result = _run_asr_once(
            video_path, folder, backend=backend, model=model, language=language,
            prompt=prompt, max_seconds=max_seconds, chunk_seconds=chunk_seconds,
            concurrency=concurrency, force=force, progress=progress,
        )
        if (allow_local_fallback and backend == "auto" and result.get("status") == "failed"
                and result.get("backend") == "siliconflow" and _local_backend_available()):
            cloud_error = result.get("error")
            local_backend = _preferred_local_backend()
            if local_backend == "whisper":
                local_model = model if model in _WHISPER_MODELS else "base"
            else:
                local_model = model if model and model not in {"auto", ""} and "/" not in str(model) else None
            result = _run_asr_once(
                video_path, folder, backend=local_backend, model=local_model,
                language=language, prompt=prompt, max_seconds=max_seconds,
            )
            result["warnings"] = [f"SiliconFlow failed; attempted local {local_backend}: {cloud_error}"]
        if result.get("status") == "done":
            artifacts = {
                field: hashlib.sha256(Path(result[field]).read_bytes()).hexdigest()
                for field in ("transcript_path", "segments_path", "raw_json_path")
            }
            write_result(checkpoint, {"processing": result, "artifacts": artifacts})
        return {**result, "reused": False}
    except (RuntimeError, OSError, ValueError) as error:
        return {"status": "failed", "backend": backend, "error": str(error),
                "transcript_path": None, "segments_path": None}

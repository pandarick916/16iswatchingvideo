"""Volcano Ark Responses/Files client for frame and native-video evidence."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import socket
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from artifact_metadata import redact_error_text
from retry_utils import RETRYABLE_HTTP, backoff_seconds, parse_retry_after
from .cache import read_result, result_path, source_fingerprint, write_result
from .notes import frame_prompt, object_from_text, parse_frame_notes, parse_video_notes, video_prompt

RESPONSES_URL = "https://ark.cn-beijing.volces.com/api/v3/responses"
FILES_URL = "https://ark.cn-beijing.volces.com/api/v3/files"
DOUBAO_DEFAULT_MODEL = "doubao-seed-evolving"
DOUBAO_DEFAULT_VIDEO_MODEL = DOUBAO_DEFAULT_MODEL
MAX_UPLOAD_BYTES = 512_000_000


def _key() -> str:
    value = os.environ.get("ARK_API_KEY")
    if not value:
        raise RuntimeError("ARK_API_KEY is required for Doubao visual understanding.")
    return value


def _safe_error(raw: bytes) -> str:
    try:
        body = json.loads(raw.decode("utf-8", errors="replace"))
        detail = body.get("error") if isinstance(body, dict) else None
        if isinstance(detail, dict):
            parts = [f"{name}={redact_error_text(str(detail.get(name)))}" for name in ("code", "type", "message") if detail.get(name)]
            return ", ".join(parts) or "provider error details redacted"
    except (ValueError, TypeError):
        pass
    return redact_error_text(raw.decode("utf-8", errors="replace")[:400])


class _Retryable(RuntimeError):
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


def _call(request: Request, *, timeout: int, label: str, retryable: bool = True) -> dict:
    last: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
            if not raw.strip():
                return {}
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise RuntimeError(f"Doubao {label} returned an unexpected JSON value.")
            return payload
        except _Retryable as retry_error:
            last = retry_error
            if not retryable or attempt == 2:
                raise
            time.sleep(backoff_seconds(attempt, retry_error.retry_after))
        except HTTPError as error:
            raw = error.read(16384) if error.fp else b""
            message = f"Doubao {label} returned HTTP {error.code}: {_safe_error(raw)}"
            if retryable and error.code in RETRYABLE_HTTP and attempt < 2:
                delay = parse_retry_after(error.headers.get("Retry-After") if error.headers else None)
                time.sleep(backoff_seconds(attempt, delay))
                last = RuntimeError(message)
                continue
            raise RuntimeError(message) from error
        except URLError as error:
            reason = "timeout" if isinstance(error.reason, (TimeoutError, socket.timeout)) else type(error.reason).__name__
            raise RuntimeError(f"Could not reach Doubao {label}: {reason}") from error
        except (TimeoutError, socket.timeout) as error:
            raise RuntimeError(f"Doubao {label} timed out.") from error
        except ValueError as error:
            raise RuntimeError(f"Doubao {label} returned non-JSON data; response body was redacted.") from error
    raise RuntimeError(str(last) if last else f"Doubao {label} failed.")


def _request_json(url: str, payload: dict, *, api_key: str, timeout: int, label: str,
                  retryable: bool = True) -> dict:
    request = Request(
        url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    return _call(request, timeout=timeout, label=label, retryable=retryable)


def _response_text(response: dict) -> str:
    status = response.get("status")
    if status and status != "completed":
        raise RuntimeError("Doubao response was not completed.")
    if isinstance(response.get("output_text"), str):
        return response["output_text"]
    chunks = []
    for item in response.get("output") or []:
        if not isinstance(item, dict):
            continue
        for block in item.get("content") or []:
            if isinstance(block, dict) and block.get("type") in {"output_text", "text"} and isinstance(block.get("text"), str):
                chunks.append(block["text"])
    if not chunks:
        raise RuntimeError("Doubao Responses API response did not contain output_text.")
    return "\n".join(chunks)


def request_text_json(prompt: str, *, model: str = DOUBAO_DEFAULT_MODEL, timeout: int = 600,
                      thinking: str = "disabled") -> dict:
    response = _request_json(
        RESPONSES_URL,
        {"model": model, "thinking": {"type": thinking}, "max_output_tokens": 3072,
         "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}]},
        api_key=_key(), timeout=timeout, label="Responses text API",
    )
    return object_from_text(_response_text(response), "Doubao")


def _data_url(path: Path) -> str:
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def analyze_frames(frames: list[dict], *, model: str = DOUBAO_DEFAULT_MODEL, profile: str = "knowledge",
                   custom_prompt: str | None = None, batch_size: int = 4,
                   timeout: int = 180) -> tuple[list[dict], list[dict]]:
    key = _key()
    if batch_size <= 0:
        raise RuntimeError("Doubao vision batch size must be greater than zero.")
    notes: list[dict] = []
    errors: list[dict] = []
    for offset in range(0, len(frames), batch_size):
        batch = frames[offset:offset + batch_size]
        content = [{"type": "input_text", "text": frame_prompt(batch, profile, custom_prompt)}]
        content += [{"type": "input_image", "image_url": _data_url(Path(frame["path"]))} for frame in batch]
        try:
            response = _request_json(
                RESPONSES_URL,
                {"model": model, "input": [{"role": "user", "content": content}]},
                api_key=key, timeout=timeout, label="Responses image API",
            )
            notes.extend(parse_frame_notes(_response_text(response), batch, model=model, profile=profile, backend="doubao"))
        except (RuntimeError, OSError, ValueError) as error:
            errors.append({"frame_ids": [frame["id"] for frame in batch], "error": str(error)})
    return notes, errors


class _MultipartFile:
    def __init__(self, path: Path, fields: dict[str, str], *, field_name: str, file_name: str | None = None):
        self.path = Path(path)
        self.boundary = f"----watch16-{uuid.uuid4().hex}"
        self.prefix = bytearray()
        for name, value in fields.items():
            self.prefix.extend(f"--{self.boundary}\r\n".encode())
            self.prefix.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
            self.prefix.extend(str(value).encode("utf-8"))
            self.prefix.extend(b"\r\n")
        safe_name = (file_name or self.path.name).replace('"', "_").replace("\r", "_").replace("\n", "_")
        mime = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
        self.prefix.extend(f"--{self.boundary}\r\n".encode())
        self.prefix.extend(f'Content-Disposition: form-data; name="{field_name}"; filename="{safe_name}"\r\n'.encode())
        self.prefix.extend(f"Content-Type: {mime}\r\n\r\n".encode())
        self.suffix = f"\r\n--{self.boundary}--\r\n".encode()

    @property
    def content_type(self) -> str:
        return f"multipart/form-data; boundary={self.boundary}"

    def body(self) -> bytes:
        return bytes(self.prefix) + self.path.read_bytes() + self.suffix


def _file_get(file_id: str, *, api_key: str, timeout: int = 120) -> dict:
    request = Request(f"{FILES_URL}/{file_id}", headers={"Authorization": f"Bearer {api_key}"}, method="GET")
    return _call(request, timeout=timeout, label="Files API retrieve")


def _file_delete(file_id: str, *, api_key: str, timeout: int = 120) -> None:
    request = Request(f"{FILES_URL}/{file_id}", headers={"Authorization": f"Bearer {api_key}"}, method="DELETE")
    _call(request, timeout=timeout, label="Files API delete")


def upload_video_file(path: Path, *, fps: float, api_key: str, timeout: int = 900,
                      poll_interval: float = 2.0) -> str:
    media = Path(path)
    if not media.is_file() or media.stat().st_size <= 0:
        raise RuntimeError(f"Prepared video is missing or empty: {media}")
    if media.suffix not in {".mp4", ".mov", ".avi"}:
        raise RuntimeError("Doubao Files API video input must use a lowercase .mp4, .mov, or .avi extension.")
    if media.stat().st_size > MAX_UPLOAD_BYTES:
        raise RuntimeError("Prepared video exceeds the Files API 512 MB managed-storage limit.")
    form = _MultipartFile(
        media,
        {"purpose": "user_data", "preprocess_configs[video][fps]": str(fps)},
        field_name="file",
    )
    request = Request(
        FILES_URL, data=form.body(), method="POST",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": form.content_type},
    )
    created = _call(request, timeout=timeout, label="Files API upload", retryable=False)
    file_id = str(created.get("id") or "")
    if not file_id:
        raise RuntimeError("Doubao Files API upload response did not include a file id.")
    deadline = monotonic() + timeout
    status = str(created.get("status") or "processing")
    try:
        while status == "processing" and monotonic() < deadline:
            time.sleep(max(0.1, poll_interval))
            current = _file_get(file_id, api_key=api_key, timeout=min(timeout, 120))
            status = str(current.get("status") or "")
        if status != "active":
            raise RuntimeError(f"Doubao Files API could not activate the uploaded video: status={status or 'unknown'}")
    except BaseException:
        try:
            _file_delete(file_id, api_key=api_key)
        except RuntimeError:
            pass
        raise
    return file_id


def _video_request(file_id: str, text: str, *, api_key: str, model: str, timeout: int,
                   thinking: str) -> dict:
    return _request_json(
        RESPONSES_URL,
        {"model": model, "thinking": {"type": thinking}, "max_output_tokens": 16384,
         "input": [{"role": "user", "content": [
             {"type": "input_video", "file_id": file_id},
             {"type": "input_text", "text": text},
         ]}]},
        api_key=api_key, timeout=timeout, label="Responses video API",
    )


def _analyze_video(item: dict, *, api_key: str, model: str, profile: str, custom_prompt: str | None,
                   fps: float, upload_timeout: int, response_timeout: int, progress=None,
                   cache_dir: Path | None, force: bool, thinking: str) -> tuple[list[dict], list[dict]]:
    label = str(item.get("id") or Path(item["path"]).stem)
    prompt = video_prompt(item, profile, custom_prompt)
    checkpoint = None
    if cache_dir:
        checkpoint = result_path(cache_dir, {
            "backend": "doubao", "source": source_fingerprint(Path(item["path"])), "id": label,
            "prompt": prompt, "model": model, "fps": fps, "thinking": thinking, "schema": 4,
        })
        cached = read_result(checkpoint) if not force else None
        if cached and isinstance(cached.get("output_text"), str):
            try:
                return parse_video_notes(cached["output_text"], item, model=model, profile=profile, backend="doubao"), []
            except RuntimeError:
                pass
    file_id = None
    errors: list[dict] = []
    notes: list[dict] = []
    response_text = None
    try:
        if progress:
            progress(f"[{label}]：上传并等待云端视频可用")
        file_id = upload_video_file(Path(item["path"]), fps=fps, api_key=api_key, timeout=upload_timeout)
        if progress:
            progress(f"[{label}]：请求视觉模型")
        response = _video_request(file_id, prompt, api_key=api_key, model=model,
                                  timeout=response_timeout, thinking=thinking)
        response_text = _response_text(response)
        try:
            notes = parse_video_notes(response_text, item, model=model, profile=profile, backend="doubao")
        except RuntimeError as error:
            if "timestamps" not in str(error) and "time_base" not in str(error):
                raise
            duration_ms = int(item.get("end_ms") or 0) - int(item.get("start_ms") or 0)
            correction = prompt + (
                f"\n上次时间轴校验失败：{error}。请只使用 0 <= start_ms < end_ms <= {duration_ms} 的相对毫秒，"
                "time_base 必须为 relative。只返回完整 JSON。"
            )
            response = _video_request(file_id, correction, api_key=api_key, model=model,
                                      timeout=response_timeout, thinking=thinking)
            response_text = _response_text(response)
            notes = parse_video_notes(response_text, item, model=model, profile=profile, backend="doubao")
        if checkpoint and response_text:
            write_result(checkpoint, {"status": "completed", "output_text": response_text})
    except (RuntimeError, OSError, ValueError, TypeError) as error:
        errors.append({"evidence_ids": [label], "error": str(error)})
    finally:
        if file_id:
            try:
                _file_delete(file_id, api_key=api_key)
            except RuntimeError as error:
                errors.append({"evidence_ids": [label], "error": f"Cloud file cleanup failed: {error}"})
    return notes, errors


def analyze_video_files(video_items: list[dict], *, model: str = DOUBAO_DEFAULT_VIDEO_MODEL,
                        profile: str = "knowledge", custom_prompt: str | None = None, fps: float = 0.5,
                        upload_timeout: int = 900, response_timeout: int = 600, concurrency: int = 2,
                        progress=None, cache_dir: Path | None = None, force: bool = False,
                        thinking: str = "disabled") -> tuple[list[dict], list[dict]]:
    key = _key()
    if not 0.2 <= fps <= 5:
        raise RuntimeError("Doubao video preprocessing fps must be between 0.2 and 5.")
    if concurrency <= 0:
        raise RuntimeError("Doubao video concurrency must be greater than zero.")
    if not video_items:
        return [], []
    slots: list[tuple[list[dict], list[dict]] | None] = [None] * len(video_items)
    with ThreadPoolExecutor(max_workers=min(concurrency, len(video_items))) as pool:
        futures = {
            pool.submit(_analyze_video, item, api_key=key, model=model, profile=profile,
                        custom_prompt=custom_prompt, fps=fps, upload_timeout=upload_timeout,
                        response_timeout=response_timeout, progress=progress,
                        cache_dir=cache_dir, force=force, thinking=thinking): index
            for index, item in enumerate(video_items)
        }
        for future in as_completed(futures):
            slots[futures[future]] = future.result()
    notes: list[dict] = []
    errors: list[dict] = []
    for slot in slots:
        if slot:
            notes.extend(slot[0])
            errors.extend(slot[1])
    notes.sort(key=lambda note: (note["start_ms"], note["end_ms"], note["id"]))
    return notes, errors

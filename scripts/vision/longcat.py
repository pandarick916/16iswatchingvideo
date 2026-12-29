"""LongCat OpenAI-compatible client for frame and public-URL video evidence."""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import socket
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from artifact_metadata import redact_error_text
from retry_utils import RETRYABLE_HTTP, backoff_seconds, parse_retry_after
from .cache import read_result, result_path, source_fingerprint, write_result
from .notes import frame_prompt, object_from_text, parse_frame_notes, parse_video_notes, video_prompt

CHAT_URL = "https://api.longcat.ai/openai/v1/chat/completions"
UGUU_URL = "https://uguu.se/upload"
LONGCAT_DEFAULT_MODEL = "LongCat-2.5"
MAX_IMAGE_BYTES = 10_000_000
MAX_IMAGES_PER_REQUEST = 50
MAX_VIDEO_BYTES = 100_000_000
MAX_VIDEO_SECONDS = 3600


def _key() -> str:
    value = os.environ.get("LONGCAT_API_KEY")
    if not value:
        raise RuntimeError("LONGCAT_API_KEY is required for LongCat visual understanding.")
    return value


def _safe_error(raw: bytes) -> str:
    try:
        body = json.loads(raw.decode("utf-8", errors="replace"))
        error = body.get("error") if isinstance(body, dict) else None
        if isinstance(error, dict):
            return ", ".join(f"{name}={redact_error_text(str(error.get(name)))}" for name in ("code", "type", "message") if error.get(name)) or "provider error details redacted"
    except (ValueError, TypeError):
        pass
    return redact_error_text(raw.decode("utf-8", errors="replace")[:400])


def _json_call(request: Request, *, timeout: int, label: str, retryable: bool = True) -> dict:
    last: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=timeout) as response:
                text = response.read().decode("utf-8", errors="replace")
            if not text.strip():
                return {}
            payload = json.loads(text)
            if not isinstance(payload, dict):
                raise RuntimeError(f"LongCat {label} returned an unexpected JSON value.")
            return payload
        except HTTPError as error:
            raw = error.read(16384) if error.fp else b""
            message = f"LongCat {label} returned HTTP {error.code}: {_safe_error(raw)}"
            if retryable and error.code in RETRYABLE_HTTP and attempt < 2:
                delay = parse_retry_after(error.headers.get("Retry-After") if error.headers else None)
                time.sleep(backoff_seconds(attempt, delay))
                last = RuntimeError(message)
                continue
            raise RuntimeError(message) from error
        except URLError as error:
            reason = "timeout" if isinstance(error.reason, (TimeoutError, socket.timeout)) else type(error.reason).__name__
            raise RuntimeError(f"Could not reach LongCat {label}: {reason}") from error
        except (TimeoutError, socket.timeout) as error:
            raise RuntimeError(f"LongCat {label} timed out.") from error
        except ValueError as error:
            raise RuntimeError(f"LongCat {label} returned non-JSON data; response body was redacted.") from error
    raise RuntimeError(str(last) if last else f"LongCat {label} failed.")


def _chat(api_key: str, model: str, content: list[dict], *, timeout: int, max_tokens: int) -> dict:
    request = Request(
        CHAT_URL, method="POST",
        data=json.dumps({"model": model, "messages": [{"role": "user", "content": content}], "max_tokens": max_tokens}, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
    )
    return _json_call(request, timeout=timeout, label="chat API")


def _chat_text(payload: dict) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise RuntimeError("LongCat response did not include choices[0].")
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if isinstance(content, str) and content.strip():
        return content
    if isinstance(content, list):
        pieces = [str(block.get("text") or "").strip() for block in content if isinstance(block, dict) and block.get("type") in {"text", "output_text"}]
        if any(pieces):
            return "\n".join(piece for piece in pieces if piece)
    raise RuntimeError("LongCat response did not include assistant text content.")


def request_text_json(prompt: str, *, model: str = LONGCAT_DEFAULT_MODEL, timeout: int = 600,
                      thinking: str = "disabled") -> dict:
    payload = _chat(_key(), model, [{"type": "text", "text": prompt}], timeout=timeout, max_tokens=3072)
    return object_from_text(_chat_text(payload), "LongCat")


def _image_data(path: Path) -> str:
    if path.stat().st_size > MAX_IMAGE_BYTES:
        raise RuntimeError(f"Image {path.name} is above the 10 MB per-image limit.")
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode('ascii')}"


def analyze_frames(frames: list[dict], *, model: str = LONGCAT_DEFAULT_MODEL, profile: str = "knowledge",
                   custom_prompt: str | None = None, batch_size: int = 4,
                   timeout: int = 180) -> tuple[list[dict], list[dict]]:
    key = _key()
    if batch_size <= 0 or batch_size > MAX_IMAGES_PER_REQUEST:
        raise RuntimeError(f"LongCat image batch size must be between 1 and {MAX_IMAGES_PER_REQUEST}.")
    notes: list[dict] = []
    errors: list[dict] = []
    for offset in range(0, len(frames), batch_size):
        batch = frames[offset:offset + batch_size]
        content = [{"type": "text", "text": frame_prompt(batch, profile, custom_prompt)}]
        try:
            content += [{"type": "image_url", "image_url": {"url": _image_data(Path(frame["path"]))}} for frame in batch]
            response = _chat(key, model, content, timeout=timeout, max_tokens=8192)
            notes.extend(parse_frame_notes(_chat_text(response), batch, model=model, profile=profile, backend="longcat"))
        except (RuntimeError, OSError, ValueError) as error:
            errors.append({"frame_ids": [frame["id"] for frame in batch], "error": str(error)})
    return notes, errors


def _validate_public_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError("LongCat video_url must be a publicly reachable HTTP(S) URL.")
    return value


def _upload_to_uguu(path: Path, *, timeout: int) -> str:
    boundary = f"----watch16-{uuid.uuid4().hex}"
    safe_name = path.name.replace('"', "_").replace("\r", "_").replace("\n", "_")
    mime = mimetypes.guess_type(safe_name)[0] or "video/mp4"
    prefix = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="files[]"; filename="{safe_name}"\r\n'
        f"Content-Type: {mime}\r\n\r\n"
    ).encode()
    suffix = f"\r\n--{boundary}--\r\n".encode()
    request = Request(
        UGUU_URL, method="POST", data=prefix + path.read_bytes() + suffix,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except HTTPError as error:
        raise RuntimeError(f"Uguu upload returned HTTP {error.code}; response body was redacted.") from error
    except URLError as error:
        if isinstance(error.reason, (TimeoutError, socket.timeout)):
            raise RuntimeError("Uguu upload timed out.") from error
        raise RuntimeError(f"Could not reach Uguu upload: {type(error.reason).__name__}") from error
    try:
        payload = json.loads(raw)
    except ValueError as error:
        raise RuntimeError("Uguu upload returned non-JSON data; response body was redacted.") from error
    files = payload.get("files") if isinstance(payload, dict) else None
    first = files[0] if isinstance(files, list) and files and isinstance(files[0], dict) else None
    url = str(first.get("url") or "") if first else ""
    if not payload.get("success") or not url:
        raise RuntimeError("Uguu upload did not return a usable file URL.")
    return _validate_public_url(url)


def _analyze_video(item: dict, *, api_key: str, model: str, profile: str, custom_prompt: str | None,
                   upload_timeout: int, response_timeout: int, progress=None,
                   cache_dir: Path | None, force: bool) -> tuple[list[dict], list[dict]]:
    path = Path(item["path"])
    label = str(item.get("id") or path.stem)
    prompt = video_prompt(item, profile, custom_prompt)
    checkpoint = None
    if cache_dir:
        checkpoint = result_path(cache_dir, {
            "backend": "longcat", "source": source_fingerprint(path), "id": label,
            "prompt": prompt, "model": model, "schema": 4,
        })
        cached = read_result(checkpoint) if not force else None
        if cached and isinstance(cached.get("output_text"), str):
            try:
                return parse_video_notes(cached["output_text"], item, model=model, profile=profile, backend="longcat"), []
            except RuntimeError:
                pass
    errors: list[dict] = []
    notes: list[dict] = []
    try:
        if not path.is_file() or path.stat().st_size <= 0:
            raise RuntimeError(f"Prepared video is missing or empty: {path}")
        if path.stat().st_size > MAX_VIDEO_BYTES:
            raise RuntimeError(f"LongCat video {path.name} exceeds the 100 MB per-video limit.")
        if float(item.get("duration_seconds") or 0) >= MAX_VIDEO_SECONDS:
            raise RuntimeError("LongCat requires every video to be shorter than 3600 seconds.")
        supplied = str(item.get("public_url") or "").strip()
        url = _validate_public_url(supplied) if supplied else None
        if url is None:
            if progress:
                progress(f"[{label}]：上传到 Uguu 公网临时空间")
            url = _upload_to_uguu(path, timeout=upload_timeout)
        if progress:
            progress(f"[{label}]：请求 LongCat-2.5")
        response = _chat(
            api_key, model,
            [{"type": "text", "text": prompt}, {"type": "video_url", "video_url": {"url": url}}],
            timeout=response_timeout, max_tokens=16384,
        )
        text = _chat_text(response)
        try:
            notes = parse_video_notes(text, item, model=model, profile=profile, backend="longcat")
        except RuntimeError as error:
            if "timestamps" not in str(error) and "time_base" not in str(error):
                raise
            duration_ms = int(item.get("end_ms") or 0) - int(item.get("start_ms") or 0)
            correction = prompt + (
                f"\n格式纠正：只使用 0 <= start_ms < end_ms <= {duration_ms} 的相对毫秒，"
                "time_base 固定为 relative，只返回完整 JSON。"
            )
            response = _chat(
                api_key, model,
                [{"type": "text", "text": correction}, {"type": "video_url", "video_url": {"url": url}}],
                timeout=response_timeout, max_tokens=16384,
            )
            text = _chat_text(response)
            notes = parse_video_notes(text, item, model=model, profile=profile, backend="longcat")
        if checkpoint:
            write_result(checkpoint, {"status": "completed", "output_text": text})
        if progress:
            progress(f"[{label}]：收到 {len(notes)} 条视觉记录；Uguu 临时文件约 3 小时后自动删除")
    except (RuntimeError, OSError, ValueError, TypeError) as error:
        errors.append({"evidence_ids": [label], "error": str(error)})
    return notes, errors


def analyze_video_files(video_items: list[dict], *, model: str = LONGCAT_DEFAULT_MODEL,
                        profile: str = "knowledge", custom_prompt: str | None = None, fps: float = 0.5,
                        upload_timeout: int = 900, response_timeout: int = 600, concurrency: int = 2,
                        progress=None, cache_dir: Path | None = None, force: bool = False,
                        thinking: str = "disabled") -> tuple[list[dict], list[dict]]:
    key = _key()
    if concurrency <= 0:
        raise RuntimeError("LongCat video concurrency must be greater than zero.")
    if not video_items:
        return [], []
    slots: list[tuple[list[dict], list[dict]] | None] = [None] * len(video_items)
    with ThreadPoolExecutor(max_workers=min(concurrency, len(video_items))) as pool:
        jobs = {
            pool.submit(_analyze_video, item, api_key=key, model=model, profile=profile,
                        custom_prompt=custom_prompt, upload_timeout=upload_timeout,
                        response_timeout=response_timeout, progress=progress,
                        cache_dir=cache_dir, force=force): index
            for index, item in enumerate(video_items)
        }
        for future in as_completed(jobs):
            slots[jobs[future]] = future.result()
    notes: list[dict] = []
    errors: list[dict] = []
    for slot in slots:
        if slot:
            notes.extend(slot[0])
            errors.extend(slot[1])
    notes.sort(key=lambda note: (note["start_ms"], note["end_ms"], note["id"]))
    return notes, errors

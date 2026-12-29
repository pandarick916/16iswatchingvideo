"""Create a reviewable plan for every visual-provider transfer."""

from __future__ import annotations

import json
from pathlib import Path

PRIVACY_WARNING = "所列文案、图片或视频会离开本机并发送给第三方模型服务；请确认上传权限，并检查隐私与敏感信息。"
_ITEM_FIELDS = {
    "kind", "label", "path", "size_bytes", "duration_seconds", "character_count",
    "start_ms", "end_ms", "id", "contains_audio", "preprocess_fps",
}


def _clean_item(item: dict) -> dict:
    cleaned = {key: value for key, value in item.items() if key in _ITEM_FIELDS}
    if cleaned.get("path"):
        cleaned["path"] = str(cleaned["path"]).replace("\\", "/").rsplit("/", 1)[-1]
    return cleaned


def build_vision_plan(*, mode: str, backend: str, model: str, profile: str, source_path: Path,
                      upload_items: list[dict], stage: str = "vision", limits: dict | None = None,
                      limitations: list[str] | None = None) -> dict:
    items = [_clean_item(item) for item in upload_items]
    files = [item for item in items if item.get("path")]
    characters = sum(
        int(item.get("character_count") or 0)
        for item in items
        if item.get("kind") in {"transcript", "caption", "text"}
    )
    public_required = backend == "longcat" and mode in {"full-video", "agent-clips"} and stage != "selection"
    return {
        "schema_version": 1,
        "mode": mode,
        "stage": stage,
        "backend": backend,
        "model": model,
        "profile": profile,
        "source": {"name": Path(source_path).name, "original_uploaded": False},
        "upload_items": items,
        "upload_scope": {
            "file_count": len(files),
            "total_bytes": sum(int(item.get("size_bytes") or 0) for item in files),
            "media_seconds": round(sum(float(item.get("duration_seconds") or 0) for item in files), 3),
            "transcript_characters": characters,
            "data_kinds": sorted({str(item.get("kind") or "unknown") for item in items}),
            "audio_file_count": sum(1 for item in files if item.get("contains_audio") is True),
            "preprocess_fps": sorted({
                float(item["preprocess_fps"]) for item in files
                if isinstance(item.get("preprocess_fps"), (int, float))
                and not isinstance(item.get("preprocess_fps"), bool)
            }),
        },
        "limits": dict(limits or {}),
        "cloud_upload": {"required": bool(items), "confirmed": False, "status": "not_started"},
        "public_hosting": {
            "required": public_required,
            "service": "uguu.se" if public_required else None,
            "retention_hours_approx": 3 if public_required else None,
            "reason": (
                "LongCat video input requires a public HTTP(S) URL; the prepared clip is uploaded there."
                if public_required else None
            ),
        },
        "privacy_warning": PRIVACY_WARNING,
        "limitations": list(limitations or []),
    }


def write_vision_plan(output_dir: Path, plan: dict, *, filename: str = "vision_plan.json") -> Path:
    destination = Path(output_dir) / filename
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return destination


def update_plan_confirmation(plan: dict, *, confirmed: bool, status: str) -> dict:
    plan["cloud_upload"] = {**(plan.get("cloud_upload") or {}), "confirmed": bool(confirmed), "status": status}
    return plan

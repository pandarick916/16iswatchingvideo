"""Environment readiness check for the local-only pipeline."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import platform
import shutil
import subprocess
import sys

from settings import config_dir


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def _command(name: str, version_args: list[str] | None = None) -> dict:
    path = shutil.which(name)
    if not path:
        return {"found": False, "path": None, "version": None}
    version = None
    if version_args:
        try:
            finished = subprocess.run(
                [path, *version_args], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=15, check=False,
            )
            lines = (finished.stdout or finished.stderr or "").strip().splitlines()
            version = lines[0][:200] if lines else None
        except (OSError, subprocess.SubprocessError):
            version = None
    return {"found": True, "path": path, "version": version}


def environment_report() -> dict:
    commands = {
        "ffmpeg": _command("ffmpeg", ["-version"]),
        "ffprobe": _command("ffprobe", ["-version"]),
        "yt_dlp": _command("yt-dlp", ["--version"]),
        "whisper_cli": _command("whisper", ["--version"]),
    }
    python_ok = sys.version_info >= (3, 10)
    ready = python_ok and commands["ffmpeg"]["found"] and commands["ffprobe"]["found"] and commands["yt_dlp"]["found"]
    config = config_dir()
    return {
        "app": "16iswatchingvideo",
        "ready_for_core_workflow": bool(ready),
        "mode": "local-only",
        "python": {"version": platform.python_version(), "executable": sys.executable, "ok": python_ok},
        "commands": commands,
        "optional_packages": {
            "faster_whisper": _version("faster-whisper") or ("importable" if importlib.util.find_spec("faster_whisper") else None),
            "pillow": _version("pillow"),
            "numpy": _version("numpy"),
            "opencv": _version("opencv-python") or _version("opencv-python-headless"),
            "playwright": _version("playwright"),
        },
        "config": {"directory": str(config), "exists": config.is_dir()},
        "platform": {"system": platform.system(), "release": platform.release()},
    }


def main() -> int:
    report = environment_report()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ready_for_core_workflow"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

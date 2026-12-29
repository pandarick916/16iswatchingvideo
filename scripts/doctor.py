"""Environment readiness check for 16iswatchingvideo."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from settings import config_dir


def _package_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _command(name: str, version_args: list[str] | None = None) -> dict:
    path = shutil.which(name)
    if not path:
        return {"found": False, "path": None, "version": None}
    version = None
    if version_args:
        try:
            completed = subprocess.run(
                [path, *version_args],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
                check=False,
            )
            output = (completed.stdout or completed.stderr).strip().splitlines()
            version = output[0][:200] if output else None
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
    required_ok = python_ok and commands["ffmpeg"]["found"] and commands["ffprobe"]["found"] and commands["yt_dlp"]["found"]
    config = config_dir()
    return {
        "app": "16iswatchingvideo",
        "ready_for_core_workflow": bool(required_ok),
        "python": {
            "version": platform.python_version(),
            "executable": sys.executable,
            "ok": python_ok,
        },
        "commands": commands,
        "optional_packages": {
            "faster_whisper": _package_version("faster-whisper") or (
                "importable" if importlib.util.find_spec("faster_whisper") else None
            ),
            "pillow": _package_version("pillow"),
            "numpy": _package_version("numpy"),
            "opencv": _package_version("opencv-python") or _package_version("opencv-python-headless"),
            "playwright": _package_version("playwright"),
        },
        "credentials_present": {
            "SILICONFLOW_API_KEY": bool(os.environ.get("SILICONFLOW_API_KEY")),
            "ARK_API_KEY": bool(os.environ.get("ARK_API_KEY")),
            "LONGCAT_API_KEY": bool(os.environ.get("LONGCAT_API_KEY")),
        },
        "config": {
            "directory": str(config),
            "exists": config.is_dir(),
            "env_file": str(config / "env"),
            "env_file_exists": (config / "env").is_file(),
        },
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
        },
    }


def main() -> int:
    report = environment_report()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ready_for_core_workflow"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

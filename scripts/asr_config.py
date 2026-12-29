"""Read optional local ASR configuration and request a backend when needed."""

from __future__ import annotations

import getpass
import importlib.util
import os
import shlex
import sys
from pathlib import Path

from settings import env_file


def load_saved_environment(path: Path | None = None) -> None:
    target = Path(path) if path is not None else env_file()
    if os.environ.get("SILICONFLOW_API_KEY"):
        return
    if not target.is_file():
        return
    if os.name == "posix" and target.stat().st_mode & 0o077:
        raise RuntimeError("Saved ASR credentials must have mode 0600; refusing to load an exposed configuration.")
    for raw in target.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line[7:].lstrip()
        name, separator, value = line.partition("=")
        if separator and name.strip() == "SILICONFLOW_API_KEY":
            parsed = shlex.split(value, comments=True)
            if len(parsed) == 1 and parsed[0].strip():
                os.environ["SILICONFLOW_API_KEY"] = parsed[0]


def choose_missing_key_backend(*, interactive=None, input_fn=input, secret_fn=None, output=None):
    stream = output or sys.stderr
    has_faster = importlib.util.find_spec("faster_whisper") is not None
    print(
        "没有可用的平台转写，且未配置 SILICONFLOW_API_KEY。请选择：\n"
        "  1. 提供硅基流动密钥，使用 SenseVoiceSmall（推荐）\n"
        "  2. 使用本地 Whisper CLI（最慢，仅明确选择后运行）"
        + ("\n  3. 使用本地 faster-whisper（更快，支持词级时间戳）" if has_faster else ""),
        file=stream,
        flush=True,
    )
    if interactive is None:
        interactive = sys.stdin.isatty()
    if not interactive:
        print("当前为非交互运行：请由 Agent 询问用户，设置密钥或明确传入 --asr whisper 后继续。", file=stream)
        return None
    try:
        choice = input_fn("选择 1 / 2 / 3（回车取消）：").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if choice == "1":
        key = (secret_fn or getpass.getpass)("SILICONFLOW_API_KEY（输入不回显）：").strip()
        if key and not any(character.isspace() for character in key):
            os.environ["SILICONFLOW_API_KEY"] = key
            return "siliconflow"
    if choice == "2":
        return "whisper"
    if choice == "3" and has_faster:
        return "faster-whisper"
    return None

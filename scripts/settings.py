"""Local configuration paths owned by the 16iswatchingvideo skill."""

from __future__ import annotations

import os
from pathlib import Path


APP_NAME = "16iswatchingvideo"
CONFIG_ENV = "WATCH16_CONFIG_DIR"


def config_dir() -> Path:
    """Return the private config directory without creating it.

    WATCH16_CONFIG_DIR wins, then XDG_CONFIG_HOME, then ~/.config.
    """
    override = os.environ.get(CONFIG_ENV)
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base).expanduser() if base else Path.home() / ".config"
    return root / APP_NAME


def env_file() -> Path:
    return config_dir() / "env"


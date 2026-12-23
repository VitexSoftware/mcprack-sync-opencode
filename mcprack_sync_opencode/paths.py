"""OpenCode paths: $XDG_CONFIG_HOME/opencode, by default ~/.config/opencode."""

from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME", "")
    return (Path(base) if base else Path.home() / ".config") / "opencode"


def config_path() -> Path:
    return config_dir() / "opencode.json"


def skills_dir() -> Path:
    return config_dir() / "skills"

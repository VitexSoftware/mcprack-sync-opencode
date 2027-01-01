"""Credentials live in files of their own next to opencode.json, mode 0600;
the config only says `{file:./name}`, which OpenCode resolves against the
config file's directory."""

from __future__ import annotations

import os
import re
from pathlib import Path

from mcprack_client.write import atomic_write_text

TOKEN_FILE = "mcprack-token"
LLM_KEY_FILE = "mcprack-llm-key"

# OpenCode pastes the file into the config text before parsing it: no quotes,
# backslashes, braces or line breaks.
_SAFE_VALUE = re.compile(r"[A-Za-z0-9_.~+/=:-]+")


def reference(name: str) -> str:
    return "{file:./" + name + "}"


def read_secret(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        return ""


def write_secret(path: Path, value: str, *, dry_run: bool = False) -> bool:
    """True when the file changed (or would change)."""
    if not _SAFE_VALUE.fullmatch(value):
        raise ValueError(f"the value for {path} contains characters that cannot be stored")
    if read_secret(path) == value:
        if not dry_run:
            os.chmod(os.path.realpath(path), 0o600)
        return False
    if not dry_run:
        atomic_write_text(path, value, backup=False)
        os.chmod(os.path.realpath(path), 0o600)
    return True

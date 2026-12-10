"""Debug log that records status and secret lengths, never secret values."""

from __future__ import annotations

import os
import time
import traceback
from pathlib import Path


def log_path() -> Path:
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "."
    return Path(base) / "Token" / "token-debug.log"


def debug_log(message: str) -> None:
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size > 256 * 1024:
            path.write_text("", encoding="utf-8")
        line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + message.replace("\n", " | ")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")
    except OSError:
        pass


def log_exception(prefix: str) -> None:
    debug_log(prefix + " " + traceback.format_exc())

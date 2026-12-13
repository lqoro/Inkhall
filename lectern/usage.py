"""How much disk Inkhall uses, broken down, against what the disk has.

Everything is measured, never estimated: directories are walked (symlinks are
not followed, so nothing is counted twice or outside its folder). A walk over a big
Python environment takes a fraction of a second, so the result is cached
briefly; the Settings panel is the only caller.
"""
from __future__ import annotations

import os
import shutil
import threading
import time
from pathlib import Path

from . import config, models

REPO_DIR = Path(__file__).resolve().parent.parent
CACHE_S = 20
_cache: tuple[float, dict] | None = None
_lock = threading.Lock()


def dir_size(path: Path, *, skip: tuple[Path, ...] = ()) -> int:
    """Bytes on disk under `path`, not following symlinks, minus `skip` dirs."""
    total = 0
    skip_s = {str(p) for p in skip}
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if os.path.join(root, d) not in skip_s]
        for f in files:
            try:
                st = os.lstat(os.path.join(root, f))
            except OSError:
                continue
            # Allocated blocks where the OS reports them: sparse or compressed
            # files take less than their length.
            total += getattr(st, "st_blocks", 0) * 512 or st.st_size
    return total


def _speech_model() -> int:
    """Bytes of the speech model on disk (0 if it is not downloaded)."""
    p = models.installed_path()
    return dir_size(p) if p else 0


def report(force: bool = False) -> dict:
    global _cache
    with _lock:
        if not force and _cache and time.monotonic() - _cache[0] < CACHE_S:
            return _cache[1]
        config.ensure_dirs()
        lectures = dir_size(config.LECTURES_ROOT, skip=(config.TRASH_DIR,))
        trash = dir_size(config.TRASH_DIR)
        speech = _speech_model()
        support = dir_size(config.SUPPORT_DIR, skip=(models.MODELS_DIR,))
        # The app folder, minus things counted elsewhere or that are not part
        # of the installed app (a developer's benchmark downloads).
        app = dir_size(REPO_DIR, skip=(REPO_DIR / "bench",))
        disk = shutil.disk_usage(config.LECTURES_ROOT)
        parts = [
            {"key": "lectures", "label": "Lectures", "bytes": lectures,
             "detail": "audio, transcripts and notes in ~/Lectures"},
            {"key": "trash", "label": "Recently deleted", "bytes": trash,
             "detail": "kept 7 days so a delete can be undone, then removed"},
            {"key": "speech", "label": "Speech model", "bytes": speech,
             "detail": f"{models.MODEL.label} {speech / 1e6:.0f} MB" if speech else "not downloaded yet"},
            {"key": "app", "label": "App", "bytes": app + support,
             "detail": "program, Python environment, logs and settings"},
        ]
        result = {
            "total_bytes": sum(p["bytes"] for p in parts),
            "parts": parts,
            "disk": {"total": disk.total, "used": disk.used, "free": disk.free},
        }
        _cache = (time.monotonic(), result)
        return result

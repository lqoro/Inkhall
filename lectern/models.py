"""Inkhall's one speech model: where it lives, whether it is there, and its download.

The model is NVIDIA Parakeet TDT 0.6B v3 (CC-BY-4.0) in the int8 ONNX form that
the k2-fsa project publishes for sherpa-onnx. It runs on the CPU of any
computer, covers 25 European languages (English included) and is the same
model the Mac app uses. There is no other model and no choice to make.
Nothing is downloaded unless the user asks for it.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import tarfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import config, hardware, storage
from .parakeet import FILES

log = logging.getLogger(__name__)

MODELS_DIR = Path(os.environ.get("LECTERN_MODEL_DIR", config.SUPPORT_DIR / "models"))
SETTINGS_FILE = config.SUPPORT_DIR / "settings.json"
_MB = 1_000_000          # sizes are decimal MB, as on the download page


@dataclass(frozen=True)
class Model:
    id: str
    dir: str                # folder inside MODELS_DIR (and inside the archive)
    url: str
    size_bytes: int         # the archive
    sha256: str             # of the archive, as GitHub publishes it
    disk_mb: int            # the unpacked model files
    ram_mb: int             # peak memory while transcribing (measured, see below)
    label: str
    xrt_cpu: float          # x real time on an M-series CPU, 4 threads (measured)

    @property
    def size_mb(self) -> int:
        return round(self.size_bytes / _MB)


# Measured 2026-12-13 on an Apple M-series CPU, 4 threads, 167 s of speech in 30 s pieces:
# 5.6 s (about 30x real time), peak 2.1 GB resident; word-perfect on a spoken test text.
MODEL = Model(
    id="parakeet-tdt-0.6b-v3",
    dir="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
    url=os.environ.get(
        "LECTERN_MODEL_URL",
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
        "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2"),
    size_bytes=487_211_443,
    sha256="1495e91b59d7fc53ddca91f3431758ec99f8fa253fdb0e1e851be0f72b14b0f9",
    disk_mb=671, ram_mb=2100, label="Parakeet", xrt_cpu=30.0)


# --------------------------------------------------------------- settings
def load_settings() -> dict:
    try:
        data = json.loads(SETTINGS_FILE.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_settings(**fields) -> dict:
    cur = load_settings()
    for k, v in fields.items():
        if v is None:
            cur.pop(k, None)
        else:
            cur[k] = v
    storage.atomic_write_json(SETTINGS_FILE, cur, indent=2)
    return cur


# ------------------------------------------------------------ discovery
def installed_path(model: Model = MODEL) -> Path | None:
    d = MODELS_DIR / model.dir
    # A partial unpack must not count as installed.
    if all((d / f).is_file() for f in FILES) and \
            (d / FILES[0]).stat().st_size >= model.disk_mb * _MB * 0.9:
        return d
    return None


# Real lectures run slower than a short benchmark (a loaded machine), so
# estimates are padded, and an unknown non-Apple CPU is assumed to be half as fast.
_REAL_WORLD_SLOWDOWN = 1.5
_UNKNOWN_CPU_FACTOR = 0.5


def minutes_per_hour(hw: dict, m: Model = MODEL) -> int:
    """Rough minutes to transcribe one hour of lecture here."""
    xrt = m.xrt_cpu * (1.0 if hw.get("os") == "Darwin" else _UNKNOWN_CPU_FACTOR)
    return max(1, round(60 / xrt * _REAL_WORLD_SLOWDOWN))


def device_label(hw: dict) -> str:
    """ "MacBook Air · Apple M1 · 8 GB memory" -- whatever is known."""
    d = hw.get("device") or {}
    ram = hw.get("ram_total_mb")
    parts = [d.get("name"), d.get("chip"),
             f"{round(ram / 1024)} GB memory" if ram else None]
    return " · ".join(p for p in parts if p) or "this computer"


def active() -> tuple[Path | None, Model | None, str]:
    """The model folder to transcribe with, plus why. LECTERN_MODEL (a folder) is for developers."""
    env = os.environ.get("LECTERN_MODEL")
    if env:
        return Path(env), None, "LECTERN_MODEL"
    if p := installed_path():
        return p, MODEL, "the Inkhall speech model"
    return None, None, "not downloaded yet"


def active_path() -> Path | None:
    return active()[0]


def active_name() -> str:
    p, m, _ = active()
    return m.id if m else (p.name if p else "none")


def describe() -> dict:
    hw = hardware.snapshot()
    p, cur, why = active()
    return {
        "hardware": hw,
        "device_label": device_label(hw),
        "model": {"id": MODEL.id, "label": MODEL.label, "size_mb": MODEL.size_mb,
                  "disk_mb": MODEL.disk_mb, "ram_mb": MODEL.ram_mb,
                  "installed": installed_path() is not None,
                  "min_per_hour": minutes_per_hour(hw)},
        "active": {"id": cur.id if cur else None,
                   "file": p.name if p else None, "why": why},
        "download": DOWNLOADER.status(),
    }


# --------------------------------------------------------------- download
class DownloadError(RuntimeError):
    pass


class Downloader:
    """One download at a time, resumable, written to .part, checked, then unpacked."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict = {}
        self._cancel = threading.Event()

    def status(self) -> dict:
        with self._lock:
            return dict(self._state)

    def start(self) -> dict:
        with self._lock:
            if self._state.get("running"):
                return dict(self._state)
            self._cancel.clear()
            self._state = {"id": MODEL.id, "running": True, "bytes": 0,
                           "total": MODEL.size_bytes, "error": "",
                           "started": time.time()}
        threading.Thread(target=self._run, args=(MODEL,), daemon=True).start()
        return self.status()

    def cancel(self) -> None:
        self._cancel.set()

    def _set(self, **kw) -> None:
        with self._lock:
            self._state.update(kw)

    def _run(self, model: Model) -> None:
        try:
            self._download(model)
            self._set(running=False, done=True)
        except Exception as e:
            log.warning("model download failed: %s", e)
            self._set(running=False, error=str(e)[:300])

    def _download(self, model: Model) -> None:
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        part = MODELS_DIR / (model.dir + ".tar.bz2.part")
        have = part.stat().st_size if part.is_file() else 0

        need = model.size_bytes - have + model.disk_mb * _MB
        free = hardware_free(MODELS_DIR)
        if free is not None and free < need + 200 * _MB:
            raise DownloadError(
                f"not enough disk space: need about {need // _MB + 200} MB free")

        if have < model.size_bytes:
            self._fetch(model, part, have)
        self._set(unpacking=True)
        _check_archive(part, model)
        _unpack(part, model)
        part.unlink(missing_ok=True)

    def _fetch(self, model: Model, part: Path, have: int) -> None:
        req = urllib.request.Request(model.url)
        if have:
            req.add_header("Range", f"bytes={have}-")
        try:
            resp = urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError as e:
            if e.code == 416 and have:           # already complete
                return
            raise DownloadError(f"download refused: HTTP {e.code}") from e
        except OSError as e:
            raise DownloadError(f"could not reach the download server: {e}") from e

        with resp:
            resumed = resp.status == 206
            if have and not resumed:             # server ignored Range: restart
                have = 0
            length = resp.headers.get("Content-Length")
            total = (int(length) + have) if length else model.size_bytes
            self._set(total=total, bytes=have)
            with open(part, "ab" if have else "wb") as f:
                while True:
                    if self._cancel.is_set():
                        raise DownloadError("cancelled (partial file kept so it can resume)")
                    block = resp.read(1 << 20)
                    if not block:
                        break
                    f.write(block)
                    have += len(block)
                    self._set(bytes=have)
                f.flush()
                os.fsync(f.fileno())

        # A short read must never be installed as a model.
        if have != total:
            raise DownloadError(
                f"download incomplete ({have} of {total} bytes); run it again to resume")


def _check_archive(path: Path, model: Model) -> None:
    """Refuse to install something that is not this model, e.g. a captive
    portal's HTML page or a corrupt partial file. The partial file is removed
    so the next attempt starts clean."""
    if path.stat().st_size != model.size_bytes or _sha256(path) != model.sha256:
        path.unlink(missing_ok=True)
        raise DownloadError(
            "the downloaded speech model is damaged or incomplete (a Wi-Fi login page "
            "or a network error?). Press Download again on a working connection.")


def _unpack(path: Path, model: Model) -> None:
    """Take only the model files out of the archive (never a path from inside it),
    into a temporary folder that is renamed into place when complete."""
    tmp = MODELS_DIR / (model.dir + ".unpacking")
    _remove_model_dir(tmp)
    tmp.mkdir(parents=True)
    want = {f"{model.dir}/{f}": f for f in FILES}
    with tarfile.open(path, "r:bz2") as tar:
        for member in tar:
            name = want.get(member.name)
            if name is None or not member.isfile():
                continue
            src = tar.extractfile(member)
            with src, open(tmp / name, "wb") as out:
                shutil.copyfileobj(src, out, 1 << 20)
    if not all((tmp / f).is_file() for f in FILES):
        _remove_model_dir(tmp)
        raise DownloadError("the speech model archive is missing files")
    dest = MODELS_DIR / model.dir
    _remove_model_dir(dest)
    tmp.replace(dest)


def _remove_model_dir(d: Path) -> None:
    """Delete exactly the model's own files, then the folder if that left it
    empty. No rmtree anywhere in Inkhall (see README)."""
    if d.is_symlink() or not d.is_dir():
        return
    for f in FILES:
        (d / f).unlink(missing_ok=True)
    try:
        d.rmdir()
    except OSError:
        pass                  # something else is in there: leave it


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def hardware_free(path: Path) -> int | None:
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return None


DOWNLOADER = Downloader()

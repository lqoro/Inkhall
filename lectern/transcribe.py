"""Speech to text with Inkhall's one model, and normalization to the
click-to-jump contract. The model runs in a child process (lectern/parakeet.py)
at below-normal priority, with a deadline, so a stuck run never holds the stage
lock and its memory is returned when the lecture is done.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import threading
from pathlib import Path

from . import hardware, models
from . import platform_compat as pc

_SENT_END = re.compile(r'[.!?]["\')\]]?$')
MAX_WORDS_PER_SENT = 45          # guards a stretch with no punctuation


class TranscriptionError(RuntimeError):
    pass


def run_model(wav: Path, out_json: Path, *, progress_cb=None) -> Path:
    model = models.active_path()
    if model is None:
        raise TranscriptionError(
            "the speech model is not installed yet. Open Settings and download it.")
    if not model.is_dir():
        raise TranscriptionError(f"speech model not found: {model}")
    argv = [sys.executable, "-m", "lectern.parakeet", str(model), str(wav),
            str(out_json), str(hardware.asr_threads())]

    # Below-normal priority: on a weak machine a full-tilt model starves the
    # browser and, worse, the recorder of the NEXT lecture, which drops audio.
    # Priority is inherited, so it is set on the child, never on the backend.
    argv, extra = pc.low_priority(argv)
    out_json.unlink(missing_ok=True)
    proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                            stderr=subprocess.PIPE, text=True, errors="replace",
                            bufsize=1, cwd=str(Path(__file__).resolve().parent.parent),
                            **extra)
    # A hung run holds the stage lock and would block every later lecture
    # forever, so it gets a generous deadline and is killed.
    deadline_s = _deadline_s(wav)
    timer = threading.Timer(deadline_s, proc.kill)
    timer.daemon = True
    timer.start()
    tail: list[str] = []
    try:
        for line in proc.stderr:                   # type: ignore[union-attr]
            tail.append(line)
            del tail[:-40]
            if progress_cb:
                m = re.search(r"progress\s*=\s*(\d+)%", line)
                if m:
                    try:
                        progress_cb(int(m.group(1)))
                    except Exception:
                        pass
        rc = proc.wait()
    finally:
        timer.cancel()
        if proc.poll() is None:                    # never leave an orphan
            proc.kill()
            proc.wait()
    if rc != 0 or not out_json.is_file():
        why = (f"transcription took longer than {deadline_s / 60:.0f} min and was stopped"
               if rc in (-9, 137) else f"transcription exited {rc}")
        raise TranscriptionError(why + "\n" + "".join(tail)[-1500:])
    return out_json


_WAV_BYTES_PER_S = 32_000            # 16 kHz mono s16le
_DEADLINE_FLOOR_S = 20 * 60
_DEADLINE_X_REALTIME = 2             # Parakeet on a laptop CPU ran ~18x faster than real time


def _deadline_s(wav: Path) -> float:
    try:
        dur = wav.stat().st_size / _WAV_BYTES_PER_S
    except OSError:
        dur = 0.0
    return _DEADLINE_FLOOR_S + dur * _DEADLINE_X_REALTIME


def normalize(raw_json: Path, duration_ms: int) -> dict:
    """Turn the model's tokens into the compact transcript contract. A token
    whose text starts with a space begins a new word; everything else
    (punctuation, sub-word pieces) attaches to the current word."""
    try:
        data = json.loads(raw_json.read_text())
    except json.JSONDecodeError as e:
        raise TranscriptionError(f"transcription output is unparseable: {e}") from e

    w_text: list[str] = []
    w_t0: list[int] = []
    w_t1: list[int] = []
    w_p: list[float] = []

    for text, t0, t1 in zip(data.get("tokens", []), data.get("t0", []), data.get("t1", [])):
        piece = text.strip()
        if not piece:
            continue
        if text.startswith(" ") or not w_text:
            w_text.append(piece)
            w_t0.append(int(t0))
            w_t1.append(int(t1))
            w_p.append(1.0)
        else:
            w_text[-1] += piece
            w_t1[-1] = max(w_t1[-1], int(t1))

    # Monotonicity: a seek target must never go backwards.
    for i in range(1, len(w_t0)):
        if w_t0[i] < w_t0[i - 1]:
            w_t0[i] = w_t0[i - 1]
        if w_t1[i] < w_t0[i]:
            w_t1[i] = w_t0[i]

    w_text, w_t0, w_t1, w_p = _collapse_repeats(w_text, w_t0, w_t1, w_p)

    sents = []
    start = 0
    for i, word in enumerate(w_text):
        if _SENT_END.search(word) or (i - start + 1) >= MAX_WORDS_PER_SENT:
            sents.append({"sid": len(sents) + 1, "w0": start, "wn": i - start + 1,
                          "t0": w_t0[start], "t1": w_t1[i]})
            start = i + 1
    if start < len(w_text):
        sents.append({"sid": len(sents) + 1, "w0": start,
                      "wn": len(w_text) - start,
                      "t0": w_t0[start], "t1": w_t1[-1]})

    return {
        "schema": 1,
        "duration_ms": int(duration_ms or (w_t1[-1] if w_t1 else 0)),
        "language": "auto",
        "words": {"w": w_text, "t0": w_t0, "t1": w_t1,
                  "p": [round(x, 2) for x in w_p]},
        "sents": sents,
    }


MIN_LOOP_RUN = 3            # 3+ identical consecutive sentences is pathological
MIN_LOOP_WORDS = 4          # ignore short interjections a lecturer may repeat


def _collapse_repeats(w_text, w_t0, w_t1, w_p):
    """Remove repetition loops.

    On trailing silence or room noise, a speech model can lock into emitting
    the same sentence over and over (measured with an earlier model: one
    sentence repeated 20+ times across the last 25 seconds of a recording,
    which then poisons the notes as well). A lecturer does not say the same 4+
    word sentence three times in a row, so a run of three or more identical
    sentences is a loop: keep the first and drop the rest.
    """
    if not w_text:
        return w_text, w_t0, w_t1, w_p

    # provisional sentence split, purely to find the runs
    spans, start = [], 0
    for i, word in enumerate(w_text):
        if _SENT_END.search(word) or (i - start + 1) >= MAX_WORDS_PER_SENT:
            spans.append((start, i))
            start = i + 1
    if start < len(w_text):
        spans.append((start, len(w_text) - 1))

    key = [" ".join(w_text[a:b + 1]).strip().lower() for a, b in spans]
    drop = set()
    i = 0
    while i < len(spans):
        j = i
        while j + 1 < len(spans) and key[j + 1] == key[i]:
            j += 1
        run = j - i + 1
        if run >= MIN_LOOP_RUN and len(key[i].split()) >= MIN_LOOP_WORDS:
            for k in range(i + 1, j + 1):          # keep the first occurrence
                drop.update(range(spans[k][0], spans[k][1] + 1))
        i = j + 1

    if not drop:
        return w_text, w_t0, w_t1, w_p
    keep = [i for i in range(len(w_text)) if i not in drop]
    return ([w_text[i] for i in keep], [w_t0[i] for i in keep],
            [w_t1[i] for i in keep], [w_p[i] for i in keep])


def sentence_text(t: dict, s: dict) -> str:
    w = t["words"]["w"]
    return " ".join(w[s["w0"]: s["w0"] + s["wn"]])


def to_plain_text(t: dict, per_para: int = 6) -> str:
    """Paragraphed reading copy with a timestamp per paragraph."""
    out, buf = [], []
    for i, s in enumerate(t["sents"]):
        buf.append(sentence_text(t, s))
        if len(buf) >= per_para:
            ms = t["sents"][i - len(buf) + 1]["t0"]
            out.append(f"[{ms//60000:02d}:{ms//1000%60:02d}] " + " ".join(buf))
            buf = []
    if buf:
        ms = t["sents"][-len(buf)]["t0"]
        out.append(f"[{ms//60000:02d}:{ms//1000%60:02d}] " + " ".join(buf))
    return "\n\n".join(out) + "\n"

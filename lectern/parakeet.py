"""Speech to text with Inkhall's one model, NVIDIA Parakeet TDT 0.6B v3 (ONNX,
int8, run by sherpa-onnx). Runs as a child process so the 0.7 GB model leaves
memory when a lecture is done and a stuck run can be killed:

    python -m lectern.parakeet MODEL_DIR WAV OUT_JSON THREADS

WAV is 16 kHz mono s16le. OUT_JSON gets {"tokens": [...], "t0": [ms], "t1": [ms]};
a token that starts with a space begins a new word. Progress goes to stderr as
"progress = N%".

The audio is decoded in pieces of about half a minute, each cut at the quietest
moment of its last few seconds: the encoder's memory grows with the length of
what it is given, and a two-hour lecture must not need gigabytes.
"""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

RATE = 16000
PIECE_S = 30            # decode this much at a time (30 s: fastest, same memory)
SEARCH_S = 6            # look for a quiet cut in the last SEARCH_S seconds
FRAME = RATE // 50      # 20 ms frames when looking for that cut

FILES = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")


def quiet_cut(a) -> int:
    """Index of the quietest 20 ms frame in the last SEARCH_S seconds of `a`."""
    import numpy as np
    lo = max(0, len(a) - SEARCH_S * RATE)
    tail = a[lo: lo + (len(a) - lo) // FRAME * FRAME]
    if len(tail) < FRAME:
        return len(a)
    energy = (tail.reshape(-1, FRAME) ** 2).sum(axis=1)
    return lo + int(energy.argmin()) * FRAME + FRAME // 2


def transcribe(model_dir: Path, wav_path: Path, threads: int, progress=None) -> dict:
    import numpy as np
    import sherpa_onnx
    enc, dec, join, tok = (str(model_dir / f) for f in FILES)
    rec = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=enc, decoder=dec, joiner=join, tokens=tok, num_threads=threads,
        model_type="nemo_transducer", decoding_method="greedy_search")
    out = {"tokens": [], "t0": [], "t1": []}
    with wave.open(str(wav_path)) as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise SystemExit(f"{wav_path}: need 16 kHz mono 16-bit audio")
        total = w.getnframes()
        done = 0                                   # samples already decoded
        carry = np.zeros(0, np.float32)
        while True:
            raw = w.readframes(PIECE_S * RATE - len(carry))
            a = np.concatenate([carry, np.frombuffer(raw, np.int16).astype(np.float32) / 32768])
            last = not raw or done + len(a) >= total
            if not len(a):
                break
            cut = len(a) if last else quiet_cut(a)
            s = rec.create_stream()
            s.accept_waveform(RATE, a[:cut])
            rec.decode_stream(s)
            r = s.result
            durs = list(getattr(r, "durations", None) or [])
            for i, (text, t) in enumerate(zip(r.tokens, r.timestamps)):
                t0 = round((done / RATE + t) * 1000)
                d = durs[i] if i < len(durs) else 0.08
                out["tokens"].append(text)
                out["t0"].append(t0)
                out["t1"].append(t0 + round(d * 1000))
            done += cut
            carry = a[cut:]
            if progress:
                progress(min(100, done * 100 // max(1, total)))
            if last:
                break
    return out


def main(argv: list[str]) -> int:
    model_dir, wav_path, out_path, threads = Path(argv[0]), Path(argv[1]), Path(argv[2]), int(argv[3])
    doc = transcribe(model_dir, wav_path, threads,
                     progress=lambda p: print(f"progress = {p}%", file=sys.stderr, flush=True))
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc))
    tmp.replace(out_path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

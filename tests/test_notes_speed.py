"""The post-Stop notes stage, faster without weaker safety: per-stage timing,
notes computed beside the archive, and map results computed during the
recording from the live draft and reused after Stop.

A fake model only -- never whisper or the network.
Run: python -m unittest discover -s tests"""
import importlib, json, logging, os, shutil, sys, tempfile, threading, time, unittest
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401

GB = 1024 ** 3
SEAM_MS = 60000


# No test here may reach a real even from a thread that outlives its
# test's mocks: every HTTP request fails at the source.
def _no_network(*a, **k):
    raise AssertionError("a test tried to make a network request")


_GUARD = mock.patch.object(urllib.request, "urlopen", _no_network)


def setUpModule():
    _GUARD.start()


def tearDownModule():
    _GUARD.stop()


def fresh(tmp):
    os.environ["LECTERN_ROOT"] = str(Path(tmp) / "Lectures")
    os.environ["LECTERN_SUPPORT"] = str(Path(tmp) / "support")
    os.environ.setdefault("LECTERN_WARMUP", "0")
    for name in [m for m in sys.modules if m.startswith("lectern")]:
        del sys.modules[name]
    config = importlib.import_module("lectern.config")
    config.ensure_dirs()
    return config


def wait_for(pred, timeout=5.0, what="condition"):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.01)
    raise AssertionError(f"timed out waiting for {what}")


# ------------------------------------------------------------- transcripts
def lecture_words(minutes, seed=0):
    """(words, t0s): a lecture of distinct-ish content words, ~13 sentences a
    minute, every sentence ending in a full stop."""
    words, t0s = [], []
    t, k = 0, seed
    while t < minutes * 60000:
        n = 9 + k % 6
        for j in range(n):
            k += 1
            w = f"topic{k % 97}x{(k * 7) % 53}"
            words.append(w + ("." if j == n - 1 else ""))
            t0s.append(t)
            t += 380
    return words, t0s


def build(words, t0s):
    """The transcript contract (transcribe.normalize's shape) from words."""
    sents, start = [], 0
    for i, w in enumerate(words):
        if w.endswith("."):
            sents.append({"sid": len(sents) + 1, "w0": start, "wn": i - start + 1,
                          "t0": t0s[start], "t1": t0s[i] + 300})
            start = i + 1
    if start < len(words):
        sents.append({"sid": len(sents) + 1, "w0": start, "wn": len(words) - start,
                      "t0": t0s[start], "t1": t0s[-1] + 300})
    return {"schema": 1, "duration_ms": (t0s[-1] + 300) if t0s else 0,
            "language": "en",
            "words": {"w": list(words), "t0": list(t0s), "t1": [x + 300 for x in t0s],
                      "p": [1.0] * len(words)},
            "sents": sents}


def seam_draft(words, t0s):
    """What the live draft looks like beside the full pass: the same speech,
    but at every 60-second segment seam the word cut by the seam comes out
    differently -- dropped, truncated, or closed with a spurious full stop
    (an engine punctuates the end of its audio)."""
    out_w, out_t = [], []
    seam, kind = SEAM_MS, 0
    for w, t in zip(words, t0s):
        if t >= seam:
            seam += SEAM_MS
            kind += 1
            if kind % 3 == 0:
                continue                                   # dropped
            if kind % 3 == 1:
                w = w[:max(1, len(w) // 2)] + ("." if w.endswith(".") else "")
            else:
                w = w if w.endswith(".") else w + "."      # spurious sentence end
        out_w.append(w)
        out_t.append(t)
    return out_w, out_t


class FakeModel:
    """Stands in for notes._chat. A map call returns three notes: the 3rd,
    6th and 9th numbered sentences verbatim, each citing itself. `inject`
    adds a fourth note: that word followed by the 3rd sentence, citing it --
    wording only the transcript this call saw may contain (a mishearing in
    the draft). `paraphrase` appends words that are in no transcript, as a
    model writing "in its own words" does. A reduce returns nothing."""

    PARAPHRASE = "summarised concisely"

    def __init__(self, fail=False, block=None, inject=None, delay=0.0, paraphrase=False):
        self.maps, self.reduces = [], 0
        self.fail, self.block, self.inject, self.delay = fail, block, inject, delay
        self.paraphrase = paraphrase
        self.lock = threading.Lock()
        self.started = threading.Event()
        self.returned = threading.Event()

    def __call__(self, system, user, schema, **kw):
        self.started.set()
        try:
            return self._answer(user, schema)
        finally:
            self.returned.set()

    def _answer(self, user, schema):
        if self.block is not None:
            self.block.wait(10)
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise TimeoutError("model timed out")
        if "bullets" not in schema.get("properties", {}):
            with self.lock:
                self.reduces += 1
            return {"summary": "", "quiz": []}
        lines = [l for l in user.splitlines() if l.startswith("[")]
        picked = []
        for i in (2, 5, 8):
            line = lines[min(i, len(lines) - 1)]
            picked.append((int(line[1:line.index("]")]), line.split("] ", 1)[1]))
        with self.lock:
            self.maps.append(picked[0][0])
        tail = f" {self.PARAPHRASE}" if self.paraphrase else ""
        bullets = [{"text": text + tail, "cites": [sid]} for sid, text in picked]
        if self.inject:
            bullets.append({"text": f"{self.inject} {picked[0][1]}", "cites": [picked[0][0]]})
        return {"topic": "", "bullets": bullets, "terms": []}


class Base(unittest.TestCase):
    RAM = 32 * GB

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        env = mock.patch.dict(os.environ, {"LECTERN_NOTES": "llm"})
        env.start()
        self.addCleanup(env.stop)
        self.config = fresh(self.tmp)
        self.storage = importlib.import_module("lectern.storage")
        self.Lecture = self.storage.Lecture
        self.notes = importlib.import_module("lectern.notes")
        self.pipeline = importlib.import_module("lectern.pipeline")
        self.premap = importlib.import_module("lectern.premap")
        self.live = importlib.import_module("lectern.live")
        self.recovery = importlib.import_module("lectern.recovery")
        for target, value in ((self.pipeline.hardware, "effective_ram_bytes"),):
            p = mock.patch.object(target, value, lambda *a, **k: self.RAM)
            p.start()
            self.addCleanup(p.stop)
        # Never the network: no no unload request.
        for name, value in (("_post", lambda *a, **k: {}), ("available", lambda: True)):
            p = mock.patch.object(self.notes, name, value)
            p.start()
            self.addCleanup(p.stop)

    def model(self, **kw):
        fake = FakeModel(**kw)
        p = mock.patch.object(self.notes, "_chat", fake)
        p.start()
        self.addCleanup(p.stop)
        return fake

    def norm(self, text):
        return " ".join(text.lower().split())


# =================================================================== timing
class PipelineHarness(Base):
    def setUp(self):
        super().setUp()
        self.p = self.pipeline.Pipeline()
        self.doc = build(*lecture_words(14))
        self.jobs = []                       # Jobs run directly, outside self.p
        self.addCleanup(self.join_notes)     # runs before the mocks are undone

    def join_notes(self):
        """No notes thread outlives its test (and its mocks)."""
        for job in list(self.p._jobs.values()) + self.jobs:
            run = job.notes_run
            if run is not None:
                run.cancel.set()
                self.assertTrue(run.done.wait(10), "a notes thread did not finish")
        wait_for(lambda: not self.pipeline.NOTES_LOCK.busy(), what="notes slot freed")

    def wait_done(self, *ids, timeout=10):
        end = time.time() + timeout
        while time.time() < end:
            if all((self.p.job(i) or {}).get("done") for i in ids):
                return
            time.sleep(0.01)
        self.fail(f"jobs did not finish: {[self.p.job(i) for i in ids]}")

    def stages(self, lec, *, archive=None, concat=None):
        def transcribe(job, l):
            self.storage.atomic_write_json(l.transcript_path, self.doc)

        def default(job, l):
            time.sleep(0.02)
        return {"_concat": concat or default, "_transcribe": transcribe,
                "_archive": archive or default}




# ================================================================= overlap


# ============================================================ premap: cache


# =========================================================== premap: worker






if __name__ == "__main__":
    unittest.main()

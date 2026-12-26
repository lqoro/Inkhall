"""Model selection, download, hardware heuristics, FIFO stage lock, notes guards.
No network, microphone, whisper needed.   Run: python -m unittest discover -s tests"""
import dataclasses, hashlib, http.server, importlib, os, shutil, sys, tempfile, threading, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401


def fresh_modules(tmp, **env):
    """Import lectern.* against an isolated support/models dir."""
    os.environ["LECTERN_SUPPORT"] = str(Path(tmp) / "support")
    os.environ["LECTERN_ROOT"] = str(Path(tmp) / "Lectures")
    os.environ.pop("LECTERN_MODEL", None)
    env.setdefault("LECTERN_WARMUP", "0")      # never run an engine warm-up unless a test asks
    os.environ.update(env)
    for name in [m for m in sys.modules if m.startswith("lectern")]:
        del sys.modules[name]
    return importlib.import_module("lectern.models")


def fake_model(models, model, where=None, short=False):
    d = Path(where or models.MODELS_DIR)
    d.mkdir(parents=True, exist_ok=True)
    size = model.size_mb * 1_000_000 // (3 if short else 1)
    with open(d / model.file, "wb") as f:
        f.truncate(size)


class Selection(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.m = fresh_modules(self.tmp, LECTERN_MODEL_DIR=str(Path(self.tmp) / "models"))
        self.m.LEGACY_DIR = Path(self.tmp) / "legacy"           # never touch the real ones
        self.m.BENCH_DIR = Path(self.tmp) / "bench"

    def test_nothing_installed(self):
        self.assertIsNone(self.m.active_path())
        self.assertEqual(self.m.active()[2], "none installed")





    def test_env_override(self):
        os.environ["LECTERN_MODEL"] = "/some/file.bin"
        self.assertEqual(self.m.active()[0], Path("/some/file.bin"))









class Threads(unittest.TestCase):
    def test_threads_bounds_and_override(self):
        hw = importlib.import_module("lectern.hardware")
        os.environ.pop("LECTERN_THREADS", None)
        self.assertTrue(1 <= hw.whisper_threads() <= 8)
        os.environ["LECTERN_THREADS"] = "3"
        self.assertEqual(hw.whisper_threads(), 3)
        os.environ.pop("LECTERN_THREADS")


class Fifo(unittest.TestCase):
    def test_turns_in_arrival_order(self):
        fresh_modules(tempfile.mkdtemp())
        pipeline = importlib.import_module("lectern.pipeline")
        lock, order = pipeline.FifoLock(), []
        with lock:                                   # hold it so everyone queues
            ts = []
            for i in range(6):
                t = threading.Thread(target=lambda i=i: (lock.__enter__(), order.append(i), lock.__exit__()))
                t.start(); ts.append(t); time.sleep(0.05)
        for t in ts:
            t.join(5)
        self.assertEqual(order, list(range(6)))




if __name__ == "__main__":
    unittest.main()

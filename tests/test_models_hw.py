"""The one speech model (discovery, checked download), hardware heuristics, FIFO
stage lock, notes. No network, microphone or speech engine needed.
Run: python -m unittest discover -s tests"""
import dataclasses, hashlib, http.server, importlib, io, os, shutil, sys, tarfile, tempfile, threading, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def fresh_modules(tmp, **env):
    """Import lectern.* against an isolated support/models dir."""
    os.environ["LECTERN_SUPPORT"] = str(Path(tmp) / "support")
    os.environ["LECTERN_ROOT"] = str(Path(tmp) / "Lectures")
    os.environ.pop("LECTERN_MODEL", None)
    os.environ.update(env)
    for name in [m for m in sys.modules if m.startswith("lectern")]:
        del sys.modules[name]
    return importlib.import_module("lectern.models")


def small(models, **kw):
    """The real model's shape, shrunk so a test can make one (encoder >= 0.9 MB)."""
    return dataclasses.replace(models.MODEL, disk_mb=1, **kw)


def fake_install(models, model, encoder_bytes=1_000_000, skip=()):
    d = models.MODELS_DIR / model.dir
    d.mkdir(parents=True, exist_ok=True)
    for f in models.FILES:
        if f not in skip:
            (d / f).write_bytes(b"x" * (encoder_bytes if f == models.FILES[0] else 10))
    return d


def archive(models, model, extra=()):
    """A .tar.bz2 laid out like the real one, plus any extra (name, bytes)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as tar:
        members = [(f"{model.dir}/{f}", b"x" * (1_000_000 if f == models.FILES[0] else 10))
                   for f in models.FILES] + list(extra)
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class Discovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.m = fresh_modules(self.tmp, LECTERN_MODEL_DIR=str(Path(self.tmp) / "models"))

    def test_nothing_installed(self):
        self.assertIsNone(self.m.active_path())
        self.assertEqual(self.m.active()[2], "not downloaded yet")
        self.assertFalse(self.m.describe()["model"]["installed"])

    def test_one_model_and_no_picker(self):
        self.assertEqual(self.m.MODEL.id, "parakeet-tdt-0.6b-v3")
        for gone in ("CATALOG", "BY_ID", "recommend", "fits"):
            self.assertFalse(hasattr(self.m, gone), gone)

    def test_installed_model_is_used(self):
        m = small(self.m)
        d = fake_install(self.m, m)
        self.assertEqual(self.m.installed_path(m), d)

    def test_partial_unpack_is_not_installed(self):
        m = small(self.m)
        fake_install(self.m, m, skip=("tokens.txt",))
        self.assertIsNone(self.m.installed_path(m))
        fake_install(self.m, m, encoder_bytes=1000)          # truncated encoder
        self.assertIsNone(self.m.installed_path(m))

    def test_env_override(self):
        os.environ["LECTERN_MODEL"] = "/some/model-folder"
        self.addCleanup(os.environ.pop, "LECTERN_MODEL", None)
        self.assertEqual(self.m.active()[0], Path("/some/model-folder"))

    def test_windows_estimate_is_slower_than_a_mac(self):
        mac = self.m.minutes_per_hour({"os": "Darwin"})
        pc = self.m.minutes_per_hour({"os": "Windows"})
        self.assertGreater(pc, mac)
        self.assertEqual(self.m.hardware.effective_ram_bytes(8 * 2**30, "Darwin"), 8 * 2**30)
        self.assertIsNone(self.m.hardware.effective_ram_bytes(0, "Windows"))


class Download(unittest.TestCase):
    def serve(self, payload):
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_GET(h):
                start = 0
                rng = h.headers.get("Range")
                if rng:
                    start = int(rng.split("=")[1].rstrip("-"))
                    h.send_response(206)
                else:
                    h.send_response(200)
                body = payload[start:]
                h.send_header("Content-Length", str(len(body)))
                h.end_headers()
                h.wfile.write(body)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        return f"http://127.0.0.1:{srv.server_port}/model.tar.bz2"

    def wait(self, dl):
        for _ in range(400):
            if not dl.status().get("running"):
                return dl.status()
            time.sleep(0.05)
        self.fail("download did not finish")

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.m = fresh_modules(self.tmp, LECTERN_MODEL_DIR=str(Path(self.tmp) / "models"))

    def use(self, payload, **kw):
        """Point the downloader at a local server holding payload."""
        url = self.serve(payload)
        model = small(self.m, url=url, size_bytes=len(payload),
                      sha256=hashlib.sha256(payload).hexdigest(), **kw)
        self.m.MODEL = model                       # Downloader.start() reads the global
        return model

    def test_download_resume_and_unpack(self):
        payload = archive(self.m, small(self.m), extra=[("../evil.txt", b"no"),
                                                         ("other/encoder.int8.onnx", b"no")])
        model = self.use(payload)
        # a previous interrupted attempt left part of the archive behind
        self.m.MODELS_DIR.mkdir(parents=True)
        (self.m.MODELS_DIR / (model.dir + ".tar.bz2.part")).write_bytes(payload[: len(payload) // 2])
        self.m.DOWNLOADER.start()
        st = self.wait(self.m.DOWNLOADER)
        self.assertEqual(st.get("error"), "")
        self.assertTrue(st.get("done"))
        d = self.m.installed_path(model)
        self.assertIsNotNone(d)
        self.assertEqual(sorted(p.name for p in d.iterdir()), sorted(self.m.FILES))
        self.assertFalse((self.m.MODELS_DIR / (model.dir + ".tar.bz2.part")).exists())
        self.assertFalse((Path(self.tmp) / "evil.txt").exists())
        self.assertFalse((self.m.MODELS_DIR / "evil.txt").exists())

    def test_damaged_download_is_never_installed(self):
        payload = archive(self.m, small(self.m))
        model = self.use(payload)
        self.m.MODEL = model = dataclasses.replace(model, sha256="0" * 64)
        self.m.DOWNLOADER.start()
        st = self.wait(self.m.DOWNLOADER)
        self.assertIn("damaged", st.get("error"))
        self.assertIsNone(self.m.installed_path(model))
        self.assertFalse((self.m.MODELS_DIR / (model.dir + ".tar.bz2.part")).exists())

    def test_archive_without_the_model_files_is_refused(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:bz2") as tar:
            info = tarfile.TarInfo("index.html"); info.size = 4
            tar.addfile(info, io.BytesIO(b"<h1>"))
        model = self.use(buf.getvalue())
        self.m.DOWNLOADER.start()
        st = self.wait(self.m.DOWNLOADER)
        self.assertIn("missing files", st.get("error"))
        self.assertIsNone(self.m.installed_path(model))
        self.assertFalse((self.m.MODELS_DIR / (model.dir + ".unpacking")).exists())


class Threads(unittest.TestCase):
    def test_threads_bounds_and_override(self):
        hw = importlib.import_module("lectern.hardware")
        os.environ.pop("LECTERN_THREADS", None)
        self.assertTrue(1 <= hw.asr_threads() <= 8)
        os.environ["LECTERN_THREADS"] = "3"
        self.assertEqual(hw.asr_threads(), 3)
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


class Notes(unittest.TestCase):
    def transcript(self, n=60):
        words, sents = [], []
        for s in range(n):
            w0 = len(words)
            words += [f"concept{s}", "explains", f"mechanism{s}", "regulating", f"enzyme{s%7}", "activity."]
            sents.append({"sid": s + 1, "w0": w0, "wn": 6, "t0": s * 10000, "t1": s * 10000 + 9000})
        return {"words": {"w": words}, "sents": sents, "duration_ms": n * 10000}

    def setUp(self):
        fresh_modules(tempfile.mkdtemp())
        self.notes = importlib.import_module("lectern.notes")

    def test_notes_are_verbatim_key_lines_on_any_machine(self):
        t = self.transcript()
        doc = self.notes.generate(t)
        self.assertEqual(doc.get("engine"), "extractive")
        bullets = [b for s in doc["sections"] for b in s["bullets"]]
        self.assertTrue(bullets)
        said = {" ".join(t["words"]["w"][s["w0"]:s["w0"] + s["wn"]]) for s in t["sents"]}
        for b in bullets:
            self.assertIn(b["text"], said)
            self.assertEqual(b["tier"], "precise")

    def test_there_is_no_notes_model(self):
        for gone in ("_chat", "_generate_llm", "available", "hardware"):
            self.assertFalse(hasattr(self.notes, gone), gone)


if __name__ == "__main__":
    unittest.main()

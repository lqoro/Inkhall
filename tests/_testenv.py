"""Import this first in every test file, before anything from `lectern`.

It points the app at a throwaway folder, so no test can reach the real
~/Lectures or the app's support folder. config.py reads these variables once,
at import, so setting them later in some other test file is too late."""
import atexit, os, shutil, sys, tempfile
from pathlib import Path

TMP = tempfile.mkdtemp(prefix="lectern-test-")
atexit.register(shutil.rmtree, TMP, True)
for _name in [n for n in os.environ if n.startswith("LECTERN_")]:
    del os.environ[_name]                 # a developer's own setup may name real folders
os.environ["LECTERN_ROOT"] = os.path.join(TMP, "Lectures")
os.environ["LECTERN_SUPPORT"] = os.path.join(TMP, "support")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def fake_program(path, source=""):
    """A program that runs the Python `source`, on any system. Returns its
    real path: Windows only runs a script whose name ends in .cmd."""
    script = Path(f"{path}.py")
    script.write_text(source, encoding="utf-8")
    if os.name == "nt":
        path = Path(f"{path}.cmd")
        path.write_text(f'@"{sys.executable}" "{script}" %*\n')
    else:
        path = Path(path)
        path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n')
        path.chmod(0o755)
    return path

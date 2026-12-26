"""The suite must never open the real lecture library.
Run: python -m unittest discover -s tests"""
import re, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import _testenv  # noqa: E402,F401


class Isolation(unittest.TestCase):
    def test_every_test_file_sets_the_throwaway_folder_before_it_loads_the_app(self):
        for f in sorted(Path(__file__).parent.glob("test_*.py")):
            src = f.read_text(encoding="utf-8")
            env = re.search(r"^import _testenv\b|^from _testenv import", src, re.M)
            self.assertTrue(env, f"{f.name} must import _testenv")
            app = re.search(r"^(from|import) (lectern|tests|test_|build_app)", src, re.M)
            if app:
                self.assertLess(env.start(), app.start(), f"{f.name} loads the app before _testenv")


if __name__ == "__main__":
    unittest.main()

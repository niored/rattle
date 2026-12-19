"""M0: the engine is pure; reruns give byte-identical output."""
import ast
import pathlib
import unittest

import archie_rules
from archie_rules import decide
from archie_rules.serialize import canonical_json
from verify.vhelpers import candle_index as ci, event, session

ENGINE = ["rules.py", "position.py", "overnight.py", "proposal.py", "contracts.py", "settings.py", "serialize.py"]
BANNED_MODULES = {"time", "random", "secrets", "os", "socket", "urllib.request", "http", "requests", "pathlib",
                  "subprocess", "uuid", "io", "shutil", "tempfile", "sys"}
BANNED_CALLS = {"now", "today", "utcnow", "open", "getenv", "random", "uuid4", "monotonic", "perf_counter"}


class Purity(unittest.TestCase):
    def test_no_impure_imports_or_calls(self):
        root = pathlib.Path(archie_rules.__file__).parent
        for name in ENGINE:
            tree = ast.parse((root / name).read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        self.assertNotIn(a.name.split(".")[0], BANNED_MODULES, f"{name}: import {a.name}")
                if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    self.assertNotIn(node.module.split(".")[0], BANNED_MODULES - {"urllib"}, f"{name}: {node.module}")
                    if node.module.startswith("urllib"):
                        self.assertEqual(node.module, "urllib.parse", name)
                if isinstance(node, ast.Call):
                    f = node.func
                    called = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                    self.assertNotIn(called, BANNED_CALLS, f"{name}: calls {called}")

    def test_byte_identical_reruns(self):
        spec = {ci(9, 39): {"spy_open": "101", "spy_close": "101.4", "qqq": "201.6"}}
        inputs = session(spec, calendar=[event(9, 30)])
        a = canonical_json(decide(inputs)).encode()
        b = canonical_json(decide(inputs)).encode()
        c = canonical_json(decide(session(spec, calendar=[event(9, 30)]))).encode()
        self.assertEqual(a, b)
        self.assertEqual(a, c)
        self.assertGreater(len(a), 1000)


if __name__ == "__main__":
    unittest.main()

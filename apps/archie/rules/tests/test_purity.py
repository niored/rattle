import ast
import unittest
from pathlib import Path

ENGINE = ["contracts", "settings", "rules", "position", "overnight", "proposal", "serialize"]
FORBIDDEN_MODULES = {"time", "random", "secrets", "socket", "urllib.request", "http", "requests", "os", "subprocess",
                     "uuid", "pathlib", "io", "threading", "asyncio"}
FORBIDDEN_CALLS = {"now", "utcnow", "today", "open", "getenv", "uuid4"}


class Purity(unittest.TestCase):
    """Milestone 0: the engine is a pure function: no clock, network, randomness,
    environment or file access."""

    def test_engine_modules_import_nothing_impure(self):
        root = Path(__file__).resolve().parent.parent / "archie_rules"
        for name in ENGINE:
            tree = ast.parse((root / f"{name}.py").read_text())
            for node in ast.walk(tree):
                with self.subTest(module=name, line=getattr(node, "lineno", 0)):
                    if isinstance(node, ast.Import):
                        for a in node.names:
                            self.assertNotIn(a.name.split(".")[0], FORBIDDEN_MODULES)
                    elif isinstance(node, ast.ImportFrom) and node.module:
                        self.assertNotIn(node.module.split(".")[0], FORBIDDEN_MODULES)
                    elif isinstance(node, ast.Call):
                        fn = node.func
                        called = fn.attr if isinstance(fn, ast.Attribute) else getattr(fn, "id", "")
                        self.assertNotIn(called, FORBIDDEN_CALLS)


if __name__ == "__main__":
    unittest.main()

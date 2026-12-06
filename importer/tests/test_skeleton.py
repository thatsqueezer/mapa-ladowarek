"""WP0 placeholder tests: the importer skeleton modules are importable.

Real tests arrive with WP1 (validate) and WP2 (importer), run on fixtures.
"""

import contextlib
import importlib
import io
import unittest

MODULES = (
    "importer",
    "importer.config",
    "importer.eipa_client",
    "importer.transform",
    "importer.quality",
    "importer.validate",
    "importer.list_operators",
    "importer.main",
)


class SkeletonImportTest(unittest.TestCase):
    def test_modules_import(self):
        for name in MODULES:
            with self.subTest(module=name):
                module = importlib.import_module(name)
                self.assertTrue(module.__doc__, f"{name} has no docstring")

    def test_main_placeholder_returns_nonzero(self):
        from importer import main as cli

        with contextlib.redirect_stderr(io.StringIO()):
            code = cli.main([])
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()

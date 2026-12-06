"""All importer modules are importable and documented (WP0); the CLI rejects
a call without arguments (WP2: --out is required)."""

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

    def test_main_without_arguments_is_usage_error(self):
        from importer import main as cli

        with contextlib.redirect_stderr(io.StringIO()):
            code = cli.main([])
        self.assertEqual(code, cli.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()

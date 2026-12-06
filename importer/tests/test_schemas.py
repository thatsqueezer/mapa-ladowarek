"""JSON Schema validation (jsonschema — CI/tests only; skipped locally when missing)."""

import io
import unittest
from contextlib import redirect_stdout

from importer.tests import helpers as h


class SchemaTest(unittest.TestCase):
    def test_all_documents_valid(self):
        h.jsonschema_validators()  # skip (or fail in CI) without jsonschema
        from tools import check_schemas
        with redirect_stdout(io.StringIO()) as out:
            code = check_schemas.main(["--require"])
        self.assertEqual(code, 0, out.getvalue())
        self.assertIn("błędy: 0", out.getvalue())

    def test_eight_schemas(self):
        validators = h.jsonschema_validators()
        self.assertEqual(sorted(validators), ["adhoc_interpretation", "dynamic", "meta", "network_stats",
                                              "networks", "quality", "stations", "tariffs"])

    def test_check_schemas_skips_cleanly(self):
        """Without jsonschema the tool prints a skip message and exits 0 (2 with --require)."""
        import builtins
        from tools import check_schemas
        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "jsonschema":
                raise ImportError(name)
            return real_import(name, *args, **kwargs)

        builtins.__import__ = fake_import
        try:
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(check_schemas.main([]), 0)
            self.assertIn("POMINIĘTO", out.getvalue())
            with redirect_stdout(io.StringIO()), unittest.mock.patch("sys.stderr", new=io.StringIO()):
                self.assertEqual(check_schemas.main(["--require"]), 2)
        finally:
            builtins.__import__ = real_import


import unittest.mock  # noqa: E402

if __name__ == "__main__":
    unittest.main()

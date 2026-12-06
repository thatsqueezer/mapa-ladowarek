"""importer/validate.py on real data, fixtures and deliberately broken examples (PLAN §6 WP1)."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from importer import validate
from importer.tests import helpers as h

OPERATOR_FILES = [os.path.join(h.REAL, "operator.json"), os.path.join(h.SYNTHETIC, "operator.json")]


def run_rules(target, doc, operators=None, bases=None):
    report = validate.Report()
    network_ids = {n["id"] for n in bases["networks"]["networks"]}
    if target == "networks":
        validate.check_networks(report, doc, operators)
    elif target == "interpretation":
        validate.check_interpretation(report, doc, network_ids)
    elif target == "tariffs":
        validate.check_tariffs(report, doc, network_ids)
    else:
        tmp = tempfile.mkdtemp()
        try:
            for name in ("stations", "dynamic", "meta", "network_stats", "quality"):
                shutil.copy(os.path.join(h.SITE, f"{name}.json"), tmp)
            with open(os.path.join(tmp, f"{target}.json"), "w", encoding="utf-8") as handle:
                json.dump(doc, handle, ensure_ascii=False)
            data_networks = {n["id"] for n in h.load(os.path.join(h.DATA, "networks.json"))["networks"]}
            lit_ids = {r["id"] for r in h.load(os.path.join(h.DATA, "adhoc_interpretation.json"))["literal_rules"]}
            validate.check_site_data(report, tmp, data_networks, lit_ids)
        finally:
            shutil.rmtree(tmp)
    return report


class RepositoryDataTest(unittest.TestCase):
    def test_data_dir_is_valid(self):
        report = validate.validate_data_dir(h.DATA, OPERATOR_FILES, h.SITE, h.PRICING_CASES)
        self.assertEqual(report.errors, [])

    def test_example_data_is_marked(self):
        report = validate.validate_data_dir(h.DATA)
        self.assertTrue(any(validate.EXAMPLE_MARK in w for w in report.warnings))

    def test_cli_ok(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = validate.main([h.DATA, "--site-data", h.SITE, "--pricing-cases", h.PRICING_CASES]
                                 + [arg for path in OPERATOR_FILES for arg in ("--operators", path)])
        self.assertEqual(code, 0, err.getvalue())
        self.assertIn("OK", out.getvalue())

    def test_cli_strict_rejects_examples(self):
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(validate.main([h.DATA, "--strict"]), 1)


class InvalidExamplesTest(unittest.TestCase):
    """Every case in importer/tests/invalid/*.json must be rejected with the expected message."""

    @classmethod
    def setUpClass(cls):
        cls.bases = h.base_documents()

    def test_bases_are_valid(self):
        for target in ("networks", "interpretation", "tariffs", "dynamic"):
            with self.subTest(target=target):
                self.assertEqual(run_rules(target, self.bases[target], bases=self.bases).errors, [])

    def test_rules_layer(self):
        cases = [c for c in h.invalid_cases() if c["layer"] == "rules"]
        self.assertGreaterEqual(len(cases), 30)
        for case in cases:
            with self.subTest(case=f"{case['file']}:{case['name']}"):
                doc = h.apply_ops(self.bases[case["target"]], case["ops"])
                report = run_rules(case["target"], doc, case.get("operators"), self.bases)
                self.assertTrue(report.errors, "walidator nie zgłosił błędu")
                joined = "\n".join(report.errors)
                for text in case["expect"]:
                    self.assertIn(text, joined)

    def test_schema_layer(self):
        validators = h.jsonschema_validators()
        names = {"networks": "networks", "interpretation": "adhoc_interpretation", "tariffs": "tariffs",
                 "stations": "stations", "dynamic": "dynamic", "quality": "quality"}
        from tools.check_schemas import schema_errors
        cases = [c for c in h.invalid_cases() if c["layer"] == "schema"]
        self.assertGreaterEqual(len(cases), 15)
        for case in cases:
            with self.subTest(case=f"{case['file']}:{case['name']}"):
                doc = h.apply_ops(self.bases[case["target"]], case["ops"])
                errors = schema_errors(validators[names[case["target"]]], doc, case["target"])
                self.assertTrue(errors, "schemat nie zgłosił błędu")
                joined = "\n".join(errors)
                for text in case["expect"]:
                    self.assertIn(text, joined)


class CliExitCodeTest(unittest.TestCase):
    def test_broken_dir_exits_nonzero_with_message(self):
        tmp = tempfile.mkdtemp()
        try:
            for name in ("networks.json", "adhoc_interpretation.json", "tariffs.json"):
                shutil.copy(os.path.join(h.DATA, name), tmp)
            tariffs = h.load(os.path.join(tmp, "tariffs.json"))
            tariffs["tariffs"][0]["currency"] = "EUR"
            tariffs["tariffs"].append(dict(tariffs["tariffs"][1]))
            with open(os.path.join(tmp, "tariffs.json"), "w", encoding="utf-8") as handle:
                json.dump(tariffs, handle, ensure_ascii=False)
            result = subprocess.run([sys.executable, "-m", "importer.validate", tmp], cwd=h.REPO,
                                    capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 1)
            self.assertIn("currency musi być \"PLN\"", result.stderr)
            self.assertIn("zduplikowane id", result.stderr)
            self.assertIn("NIEPOPRAWNE", result.stdout)
        finally:
            shutil.rmtree(tmp)

    def test_invalid_json_and_missing_dir(self):
        tmp = tempfile.mkdtemp()
        try:
            for name in ("networks.json", "adhoc_interpretation.json"):
                shutil.copy(os.path.join(h.DATA, name), tmp)
            with open(os.path.join(tmp, "tariffs.json"), "w", encoding="utf-8") as handle:
                handle.write("{\"tariffs\": [")
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                self.assertEqual(validate.main([tmp]), 1)
            self.assertIn("niepoprawny JSON", err.getvalue())
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(validate.main([os.path.join(tmp, "missing")]), 2)
        finally:
            shutil.rmtree(tmp)

    def test_garbage_does_not_crash(self):
        report = validate.Report()
        validate.check_tariffs(report, {"tariffs": [{"id": "x", "rules": [{"match": "?"}, 5]}, "y"]}, set())
        validate.check_networks(report, {"networks": "nope"})
        validate.check_interpretation(report, [], set())
        self.assertTrue(report.errors)


if __name__ == "__main__":
    unittest.main()

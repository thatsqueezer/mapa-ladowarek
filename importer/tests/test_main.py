"""CLI: --only dynamic, usage errors, list_operators, performance on the perf dataset (PLAN §6 WP2)."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout

from importer import list_operators, transform
from importer import main as cli
from importer.tests import helpers as h

GENERATED_AT = "2026-12-06T09:50:00Z"
LATER = "2026-12-06T10:05:00Z"


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.out = os.path.join(self.tmp, "out")

    def run_cli(self, *argv):
        with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()):
            code = cli.main(list(argv))
        return code, err.getvalue()

    def outputs(self):
        return {n[:-5]: h.load(os.path.join(self.out, n)) for n in os.listdir(self.out)} if os.path.isdir(self.out) else {}


class OnlyDynamicTest(CliTestCase):
    def test_requires_previous_dir(self):
        code, log = self.run_cli("--out", self.out, "--fixtures", h.SYNTHETIC, "--only", "dynamic")
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("--previous-dir", log)
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        code, log = self.run_cli("--out", self.out, "--fixtures", h.SYNTHETIC, "--only", "dynamic", "--previous-dir", empty)
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertEqual(self.outputs(), {})

    def test_dynamic_from_previous_stations(self):
        fixtures = os.path.join(self.tmp, "eipa")
        os.makedirs(fixtures)
        shutil.copy(os.path.join(h.SYNTHETIC, "dynamic.json"), fixtures)  # only the dynamic file is needed
        code, log = self.run_cli("--out", self.out, "--fixtures", fixtures, "--only", "dynamic",
                                 "--previous-dir", h.SITE, "--generated-at", LATER)
        self.assertEqual(code, 0, log)
        got = self.outputs()
        site = {name: h.load(os.path.join(h.SITE, f"{name}.json")) for name in cli.OUTPUT_FILES}
        self.assertEqual(got["stations"], site["stations"])
        self.assertEqual(got["dynamic"], site["dynamic"])
        self.assertEqual(got["meta"]["stations_generated_at"], site["meta"]["stations_generated_at"])
        self.assertEqual(got["meta"]["dynamic_generated_at"], LATER)
        self.assertEqual(got["meta"]["eipa_generated"], site["meta"]["eipa_generated"])
        self.assertEqual(got["network_stats"]["networks"], site["network_stats"]["networks"])
        q = got["quality"]
        self.assertTrue(q["ok"])
        self.assertEqual(q["counts"], site["quality"]["counts"])
        self.assertEqual(q["previous"]["features_drop_pct"], 0.0)
        self.assertEqual(q["filtered"]["non_electric_stations"], site["quality"]["filtered"]["non_electric_stations"])
        self.assertEqual(q["unmapped_operators_top"], site["quality"]["unmapped_operators_top"])
        validators = h.jsonschema_validators()
        from tools.check_schemas import schema_errors
        for name, doc in got.items():
            self.assertEqual(schema_errors(validators[name], doc, name), [])

    def test_only_and_all_are_exclusive(self):
        code, _ = self.run_cli("--out", self.out, "--only", "dynamic", "--all")
        self.assertEqual(code, cli.EXIT_USAGE)


class UsageTest(CliTestCase):
    def test_errors(self):
        cases = [
            (["--fixtures", h.SYNTHETIC, "--generated-at", "2026-12-06 09:50"], "--generated-at"),
            (["--fixtures", os.path.join(self.tmp, "missing")], "brak pliku"),
            (["--fixtures", h.SYNTHETIC, "--save-raw", self.tmp], "--save-raw"),
        ]
        for argv, expected in cases:
            with self.subTest(argv=argv):
                code, log = self.run_cli("--out", self.out, *argv)
                self.assertEqual(code, cli.EXIT_USAGE)
                self.assertIn(expected, log)
        self.assertEqual(self.outputs(), {})

    def test_broken_manual_data(self):
        data = os.path.join(self.tmp, "data")
        shutil.copytree(h.DATA, data)
        networks = h.load(os.path.join(data, "networks.json"))
        networks["networks"][0]["eipa_operator_name_patterns"][0]["pattern"] = "(?i)greenway"
        cli.write_atomic(os.path.join(data, "networks.json"), cli.dumps(networks))
        code, log = self.run_cli("--out", self.out, "--fixtures", h.SYNTHETIC, "--data-dir", data)
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("flagi", log)

    def test_malformed_eipa_file(self):
        fixtures = os.path.join(self.tmp, "eipa")
        shutil.copytree(h.SYNTHETIC, fixtures)
        with open(os.path.join(fixtures, "point.json"), "w", encoding="utf-8") as handle:
            handle.write('{"items": []}')
        code, log = self.run_cli("--out", self.out, "--fixtures", fixtures)
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertIn("point", log)

    def test_compact_and_pretty_output(self):
        self.run_cli("--out", self.out, "--fixtures", h.SYNTHETIC, "--generated-at", GENERATED_AT)
        with open(os.path.join(self.out, "dynamic.json"), encoding="utf-8") as handle:
            compact = handle.read()
        self.assertEqual(compact.count("\n"), 1)
        self.run_cli("--out", self.out, "--fixtures", h.SYNTHETIC, "--generated-at", GENERATED_AT, "--pretty")
        with open(os.path.join(self.out, "stations.json"), encoding="utf-8") as handle:
            pretty = handle.read()
        with open(os.path.join(h.SITE, "stations.json"), encoding="utf-8") as handle:
            self.assertEqual(pretty, handle.read(), "--pretty = format fixtures/site-data")
        self.assertEqual([n for n in os.listdir(self.out) if n.startswith(".tmp-")], [])

    def test_module_entry_point(self):
        result = subprocess.run([sys.executable, "-m", "importer.main", "--out", self.out, "--fixtures", h.REAL],
                                cwd=h.REPO, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("lokalizacje", result.stderr)


class ListOperatorsTest(CliTestCase):
    def test_rows_on_real_sample(self):
        files = transform.load_eipa_dir(h.REAL)
        rows = list_operators.operator_rows(files, h.load(os.path.join(h.DATA, "networks.json")))
        with_points = [r for r in rows if r["points"]]
        self.assertEqual([r["points"] for r in with_points], sorted((r["points"] for r in with_points), reverse=True))
        by_id = {r["operator_id"]: r for r in rows}
        self.assertEqual(by_id[1834]["network_id"], "greenway")
        self.assertEqual(by_id[233]["network_id"], "powerdot")
        self.assertIsNone(by_id[420]["network_id"])
        outputs = cli.run_full(transform.load_eipa_dir(h.REAL), h.load(os.path.join(h.DATA, "networks.json")),
                               h.load(os.path.join(h.DATA, "adhoc_interpretation.json")), GENERATED_AT)
        self.assertEqual(sum(r["points"] for r in rows), outputs["quality"]["counts"]["points"])
        top = {item["operator_id"]: item["points"] for item in outputs["quality"]["unmapped_operators_top"]}
        self.assertEqual(top, {r["operator_id"]: r["points"] for r in with_points if r["network_id"] is None})

    def test_cli_formats(self):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(list_operators.main(["--eipa-dir", h.REAL, "--format", "json", "--limit", "3"]), 0)
        rows = json.loads(out.getvalue())
        self.assertEqual(len(rows), 3)
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(list_operators.main(["--eipa-dir", h.SYNTHETIC, "--format", "csv", "--unmapped-only"]), 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], "rank,operator_id,points,pools,network_id,name,short_name")
        self.assertTrue(all(line.split(",")[4] == "" for line in lines[1:]))
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(list_operators.main(["--eipa-dir", h.SYNTHETIC, "--all"]), 0)
        self.assertIn("Syntetyczny Wodór", out.getvalue())
        with redirect_stderr(io.StringIO()):
            self.assertEqual(list_operators.main(["--eipa-dir", os.path.join(self.tmp, "none")]), 2)


class PerformanceTest(CliTestCase):
    """Full perf dataset (fixtures/eipa/perf, ~6 100 pools / ~15 300 points) in < 60 s; dynamic.json < 5 MB."""

    def test_perf_dataset(self):
        eipa = os.path.join(self.tmp, "perf")
        with redirect_stdout(io.StringIO()):
            result = subprocess.run([sys.executable, os.path.join(h.REPO, "fixtures", "eipa", "perf", "generate.py"),
                                     "--out", eipa], cwd=h.REPO, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        started = time.monotonic()
        code, log = self.run_cli("--out", self.out, "--fixtures", eipa)
        elapsed = time.monotonic() - started
        self.assertEqual(code, 0, log)
        self.assertLess(elapsed, 60)
        sizes = {name: os.path.getsize(os.path.join(self.out, f"{name}.json")) for name in cli.OUTPUT_FILES}
        self.assertLess(sizes["dynamic"], 5 * 1024 * 1024, "dynamic.json > 5 MB — PLAN §4.3: zaproponować podział")
        q = h.load(os.path.join(self.out, "quality.json"))
        self.assertGreater(q["counts"]["points"], 14000)


if __name__ == "__main__":
    unittest.main()

"""Synthetic EIPA fixture has the real-sample format and covers the required cases;
site-data matches it; the perf generator works (PLAN §6 WP1)."""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

from importer import adhoc
from importer.tests import helpers as h

RESOURCES = ("operator", "pool", "station", "point", "dynamic")


def load_eipa(directory):
    return {name: h.load(os.path.join(directory, f"{name}.json")) for name in RESOURCES + ("dictionary",)}


def key_types(records):
    out = {}
    for record in records:
        for key, value in record.items():
            out.setdefault(key, set()).add(type(value).__name__)
    return out


class SyntheticFormatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real = load_eipa(h.REAL)
        cls.syn = load_eipa(h.SYNTHETIC)

    def test_top_level_shape(self):
        self.assertNotIn("data", self.syn["dictionary"])
        self.assertEqual(sorted(self.syn["dictionary"]), sorted(self.real["dictionary"]))
        for name in RESOURCES:
            with self.subTest(resource=name):
                self.assertEqual(sorted(self.syn[name]), ["data", "generated"])
                adhoc.parse_eipa_ts(self.syn[name]["generated"])

    def test_same_keys_and_types_as_real_sample(self):
        for name in RESOURCES:
            real, syn = key_types(self.real[name]["data"]), key_types(self.syn[name]["data"])
            with self.subTest(resource=name):
                self.assertEqual(set(syn) - set(real), set(), "klucze spoza real-sample")
                for key, types in syn.items():
                    self.assertLessEqual(types, real[key], f"{name}.{key}: {types} vs {real[key]}")
        prices = [p for d in self.syn["dynamic"]["data"] for p in d["prices"]]
        self.assertEqual(key_types(prices).keys(), {"literal", "price", "unit", "ts"})
        self.assertTrue(all(isinstance(p["price"], str) for p in prices if p["price"] is not None), "ceny muszą być stringami")

    def test_required_situations(self):
        pools = self.syn["pool"]["data"]
        stations = self.syn["station"]["data"]
        dynamic = self.syn["dynamic"]["data"]
        points = {p["id"]: p for p in self.syn["point"]["data"]}
        ops = {p["operator_id"] for p in pools}
        self.assertGreaterEqual(len(pools), 30)
        self.assertLessEqual({1834, 1850, 233, 44}, ops)
        self.assertTrue({"G", "H"} <= {s["type"] for s in stations})
        self.assertIn("<img src=x onerror=alert(1)>", {p["name"] for p in pools})
        self.assertTrue(any(len({c["interfaces"][0] in (29, 11) for c in p["connectors"]}) == 2 for p in points.values()), "punkt AC+DC")
        self.assertTrue(any(d["prices"] == [] for d in dynamic), "punkt bez ceny")
        self.assertTrue(any("status" not in d and d.get("max_output_unit") is None for d in dynamic), "brak obiektu status")
        self.assertTrue(any(len(d["prices"]) >= 30 for d in dynamic), "historia cen (kilkadziesiąt wpisów)")
        literals = {p["literal"] for d in dynamic for p in d["prices"]}
        self.assertTrue({"opłata za kWh DZIEŃ", "opłata za kWh NOC", "0.50 zł/min (naliczany po 75 min)"} <= literals)
        values = {p["price"] for d in dynamic for p in d["prices"]}
        self.assertTrue({"0.00", "163.00", None} <= values)
        self.assertTrue(any(not (49 <= p["latitude"] <= 55 and 14 <= p["longitude"] <= 24.5) for p in pools), "współrzędne poza Polską")

    def test_generator_output_is_current(self):
        result = subprocess.run([sys.executable, os.path.join(h.SYNTHETIC, "generate.py"), "--check"],
                                cwd=h.REPO, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)


class SiteDataTest(unittest.TestCase):
    def test_site_data_matches_synthetic(self):
        stations = h.load(os.path.join(h.SITE, "stations.json"))
        dynamic = h.load(os.path.join(h.SITE, "dynamic.json"))["points"]
        props = [f["properties"] for f in stations["features"]]
        self.assertGreaterEqual(len(props), 30)
        names = {p["name"] for p in props}
        self.assertIn("<img src=x onerror=alert(1)>", names, "nazwa z HTML zostaje jako tekst")
        self.assertNotIn("Stacja CNG Syntetyczna", names)
        self.assertNotIn("Stacja Wodorowa Syntetyczna", names)
        self.assertTrue(any(p["kind"] == "station" for p in props))
        self.assertTrue(any(p["suspect"] for p in props))
        self.assertTrue(any(v["status"] is None for v in dynamic.values()))
        self.assertTrue(any(v["adhoc"] == [] for v in dynamic.values()))
        entries = [e for v in dynamic.values() for e in v["adhoc"]]
        self.assertTrue(all(isinstance(e["price"], (int, float)) for e in entries))
        self.assertTrue(any(e["suspect"] for e in entries))
        self.assertTrue(any(e.get("lit_rule") == "idle-fee-after-min" for e in entries))
        self.assertLessEqual(max(len(v["adhoc"]) for v in dynamic.values()), 3, "historia usunięta")


class PerfGeneratorTest(unittest.TestCase):
    def test_small_run_has_real_format(self):
        sys.path.insert(0, os.path.join(h.REPO, "fixtures", "eipa", "perf"))
        try:
            import generate as perf  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            self.assertEqual(perf.main(["--pools", "300", "--out", tmp]), 0)
            data = load_eipa(tmp)
        real = load_eipa(h.REAL)
        self.assertEqual(len(data["pool"]["data"]), 300)
        for name in RESOURCES:
            with self.subTest(resource=name):
                self.assertEqual(set(key_types(data[name]["data"])) - set(key_types(real[name]["data"])), set())
        prices = [p for d in data["dynamic"]["data"] for p in d["prices"]]
        self.assertTrue(all(isinstance(p["price"], str) for p in prices))

    def test_output_ignored_by_git(self):
        with open(os.path.join(h.REPO, ".gitignore"), encoding="utf-8") as handle:
            self.assertIn("fixtures/eipa/perf/out/", handle.read())


if __name__ == "__main__":
    unittest.main()

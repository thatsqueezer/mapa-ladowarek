"""Quality checks: runtime invariants, blockers vs --previous-dir, --force-publish, exit codes (PLAN §6 WP2)."""

import copy
import io
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr

from importer import config, quality
from importer import main as cli
from importer.tests import helpers as h

GENERATED_AT = "2026-12-06T09:50:00Z"


def site_outputs():
    return {name: h.load(os.path.join(h.SITE, f"{name}.json")) for name in cli.OUTPUT_FILES}


class InvariantsTest(unittest.TestCase):
    NETWORKS = {"greenway", "powerdot", "orlen"}

    def setUp(self):
        self.outputs = site_outputs()
        self.rules = {r["id"] for r in h.load(os.path.join(h.DATA, "adhoc_interpretation.json"))["literal_rules"]}

    def errors(self):
        return quality.check_invariants(self.outputs, self.NETWORKS, self.rules)

    def test_site_data_is_clean(self):
        self.assertEqual(self.errors(), [])

    def test_broken_outputs_are_detected(self):
        first = lambda o: o["stations"]["features"][0]["properties"]  # noqa: E731
        cases = [
            ("brak pola", lambda o: first(o).pop("network_id"), "properties"),
            ("nadmiarowe pole", lambda o: first(o).update(extra=1), "properties"),
            ("cena jako string", lambda o: o["dynamic"]["points"]["3031"]["adhoc"][0].update(price="2.69"), "price"),
            ("ujemna cena", lambda o: o["dynamic"]["points"]["3031"]["adhoc"][0].update(price=-1), "price"),
            ("nieznany typ złącza", lambda o: first(o)["points"][0]["connectors"][0].update(type="CCS"), "złącze"),
            ("współrzędne", lambda o: o["stations"]["features"][0]["geometry"].update(coordinates=[21.0, 152.0]), "współrzędne"),
            ("currents", lambda o: first(o)["points"][0].update(currents=["DC"]), "currents"),
            ("max_power", lambda o: first(o)["points"][0]["max_power_kw"].update(DC=1), "max_power_kw.DC"),
            ("nieznana sieć", lambda o: first(o).update(network_id="tesla"), "network_id"),
            ("brak punktu w dynamic", lambda o: o["dynamic"]["points"].pop("3001"), "brak wpisów"),
            ("punkt spoza stations", lambda o: o["dynamic"]["points"].update({"4242": {"availability": None, "status": None,
                                                                                      "status_ts": None, "adhoc": []}}),
             "nie występuje"),
            ("status null + availability", lambda o: o["dynamic"]["points"]["3033"].update(availability=1), "status null"),
            ("nieznana reguła", lambda o: o["dynamic"]["points"]["3021"]["adhoc"][0].update(lit_rule="nope"), "lit_rule"),
            ("params bez reguły", lambda o: o["dynamic"]["points"]["3021"]["adhoc"][0].pop("lit_rule"), "params bez lit_rule"),
            ("godziny", lambda o: first(o)["opening_hours"].append({"weekday": 9, "from": "00:00", "to": "23:59"}), "opening_hours"),
            ("duplikat Feature", lambda o: o["stations"]["features"].append(copy.deepcopy(o["stations"]["features"][0])), "zduplikowana"),
            ("network_stats", lambda o: o["network_stats"]["networks"]["greenway"]["AC"].update(n_points=0), "network_stats"),
            ("meta", lambda o: o["meta"].update(source="x"), "source"),
            ("pusta lista punktów", lambda o: first(o).update(points=[]), "points"),
        ]
        for name, mutate, expected in cases:
            with self.subTest(case=name):
                self.outputs = site_outputs()
                mutate(self.outputs)
                errors = self.errors()
                self.assertTrue(errors, "błąd nie został wykryty")
                self.assertTrue(any(expected in e for e in errors), errors)

    def test_errors_are_capped(self):
        for point in self.outputs["dynamic"]["points"].values():
            point["availability"] = 7
        errors = self.errors()
        self.assertLessEqual(len(errors), 51)

    def test_invariant_violation_blocks(self):
        outputs = site_outputs()
        outputs["dynamic"]["points"]["3031"]["adhoc"][0]["price"] = "2.69"
        report = quality.build_report(outputs, {k: 0 for k in ("non_electric_stations", "points_without_electric_connector",
                                                               "prices_null", "prices_other_unit", "prices_history_dropped",
                                                               "orphans", "suspect_prices")},
                                      GENERATED_AT, {}, network_ids=self.NETWORKS, literal_rule_ids=self.rules)
        self.assertFalse(report["ok"])
        self.assertEqual({b["code"] for b in report["blockers"]}, {"schema_invariant"})


class PreviousAndExitCodesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    def cli(self, *args, fixtures=h.SYNTHETIC):
        out = os.path.join(self.tmp, "out")
        shutil.rmtree(out, ignore_errors=True)
        argv = ["--out", out, "--generated-at", GENERATED_AT, *args]
        if fixtures:
            argv += ["--fixtures", fixtures]
        with redirect_stderr(io.StringIO()) as err:
            code = cli.main(argv)
        files = {n[:-5]: h.load(os.path.join(out, n)) for n in sorted(os.listdir(out))} if os.path.isdir(out) else {}
        return code, files, err.getvalue()

    def previous(self, drop_features=0, status_none=0):
        prev = os.path.join(self.tmp, "prev")
        os.makedirs(prev, exist_ok=True)
        stations = h.load(os.path.join(h.SITE, "stations.json"))
        dynamic = h.load(os.path.join(h.SITE, "dynamic.json"))
        # The previous publication had MORE locations / MORE statuses than the current import.
        extra = copy.deepcopy(stations["features"][:drop_features])
        for index, feature in enumerate(extra):
            feature["properties"]["id"] = feature["properties"]["pool_id"] = 900000 + index
        stations["features"].extend(extra)
        for key in list(dynamic["points"])[:status_none]:
            dynamic["points"][key] = dict(dynamic["points"][key], availability=None, status=None, status_ts=None)
        for name, doc in (("stations", stations), ("dynamic", dynamic)):
            cli.write_atomic(os.path.join(prev, f"{name}.json"), cli.dumps(doc))
        return prev

    def test_no_previous_is_a_warning(self):
        code, files, _ = self.cli()
        self.assertEqual(code, 0)
        self.assertIsNone(files["quality"]["previous"])
        self.assertIn("no_previous", [w["code"] for w in files["quality"]["warnings"]])

    def test_same_previous(self):
        code, files, _ = self.cli("--previous-dir", h.SITE)
        self.assertEqual(code, 0)
        self.assertEqual(files["quality"]["previous"], {"features": 30, "points_with_status_pct": 91.11,
                                                        "features_drop_pct": 0.0, "status_share_drop_pp": 0.0})
        self.assertNotIn("no_previous", [w["code"] for w in files["quality"]["warnings"]])

    def test_features_drop_blocks(self):
        # 30 now vs 34 before = 11.76% > 10%.
        code, files, log = self.cli("--previous-dir", self.previous(drop_features=4))
        self.assertEqual(code, cli.EXIT_BLOCKED)
        self.assertEqual(sorted(files), ["quality"], "przy blokadzie zapisujemy tylko quality.json")
        report = files["quality"]
        self.assertFalse(report["ok"])
        self.assertEqual([b["code"] for b in report["blockers"]], ["features_drop"])
        self.assertEqual(report["previous"]["features"], 34)
        self.assertIn("ZABLOKOWANY", log)

    def test_small_drop_passes(self):
        # 30 now vs 33 before = 9.09% <= 10%.
        code, files, _ = self.cli("--previous-dir", self.previous(drop_features=3))
        self.assertEqual(code, 0)
        self.assertEqual(files["quality"]["previous"]["features_drop_pct"], 9.09)

    def test_status_share_drop_blocks(self):
        # Previous run had statuses for all points; now 91.11%: drop below the threshold -> OK.
        prev = self.previous()
        dynamic = h.load(os.path.join(prev, "dynamic.json"))
        for key, value in dynamic["points"].items():
            dynamic["points"][key] = dict(value, availability=1, status=1, status_ts="2026-12-06T08:30:00Z")
        cli.write_atomic(os.path.join(prev, "dynamic.json"), cli.dumps(dynamic))
        code, files, _ = self.cli("--previous-dir", prev)
        self.assertEqual(code, 0)
        self.assertEqual(files["quality"]["previous"]["status_share_drop_pp"], 8.89)
        # Current import without statuses at all: 100% -> 0%.
        fixtures = os.path.join(self.tmp, "eipa")
        shutil.copytree(h.SYNTHETIC, fixtures)
        eipa_dynamic = h.load(os.path.join(fixtures, "dynamic.json"))
        for record in eipa_dynamic["data"]:
            record.pop("status", None)
        cli.write_atomic(os.path.join(fixtures, "dynamic.json"), cli.dumps(eipa_dynamic))
        code, files, _ = self.cli("--previous-dir", prev, fixtures=fixtures)
        self.assertEqual(code, cli.EXIT_BLOCKED)
        self.assertEqual([b["code"] for b in files["quality"]["blockers"]], ["status_share_drop"])

    def test_force_publish(self):
        code, files, log = self.cli("--previous-dir", self.previous(drop_features=10), "--force-publish")
        self.assertEqual(code, 0)
        self.assertEqual(sorted(files), ["dynamic", "meta", "network_stats", "quality", "stations"])
        report = files["quality"]
        self.assertTrue(report["force_publish"])
        self.assertFalse(report["ok"])
        self.assertIn("force_publish", [w["code"] for w in report["warnings"]])
        self.assertIn("WYMUSZONA", log)

    def test_blocked_quality_json_matches_schema(self):
        validators = h.jsonschema_validators()
        from tools.check_schemas import schema_errors
        _, files, _ = self.cli("--previous-dir", self.previous(drop_features=10))
        self.assertEqual(schema_errors(validators["quality"], files["quality"], "quality"), [])
        _, files, _ = self.cli("--previous-dir", self.previous(drop_features=10), "--force-publish")
        for name, doc in files.items():
            self.assertEqual(schema_errors(validators[name], doc, name), [])

    def test_no_features_blocks(self):
        fixtures = os.path.join(self.tmp, "empty")
        shutil.copytree(h.SYNTHETIC, fixtures)
        cli.write_atomic(os.path.join(fixtures, "pool.json"), cli.dumps({"data": [], "generated": "2026-12-06T10:35:06+01:00"}))
        code, files, _ = self.cli(fixtures=fixtures)
        self.assertEqual(code, cli.EXIT_BLOCKED)
        self.assertEqual([b["code"] for b in files["quality"]["blockers"]], ["no_features"])

    def test_threshold_from_config(self):
        prev = self.previous(drop_features=4)
        original = config.QUALITY_MAX_DROP_PCT
        config.QUALITY_MAX_DROP_PCT = 15
        try:
            code, _, _ = self.cli("--previous-dir", prev)
        finally:
            config.QUALITY_MAX_DROP_PCT = original
        self.assertEqual(code, 0)

    def test_env_number(self):
        os.environ["WP2_TEST_NUMBER"] = "12.5"
        try:
            self.assertEqual(config._env_number("WP2_TEST_NUMBER", 10), 12.5)
            os.environ["WP2_TEST_NUMBER"] = "x"
            with self.assertRaises(ValueError):
                config._env_number("WP2_TEST_NUMBER", 10)
        finally:
            del os.environ["WP2_TEST_NUMBER"]
        self.assertEqual(config._env_number("WP2_TEST_NUMBER", 10), 10)


if __name__ == "__main__":
    unittest.main()

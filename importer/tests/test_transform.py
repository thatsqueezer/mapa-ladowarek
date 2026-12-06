"""Importer transform on synthetic and real-sample fixtures (PLAN §4.2, §4.3, §6 WP2)."""

import copy
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from importer import main as cli
from importer import quality, transform, validate
from importer.tests import helpers as h
from tools import pricing_reference as ref

GENERATED_AT = "2026-12-06T09:50:00Z"
SITE_FILES = ("stations", "dynamic", "meta", "network_stats", "quality")


def manual_data():
    return h.load(os.path.join(h.DATA, "networks.json")), h.load(os.path.join(h.DATA, "adhoc_interpretation.json"))


def run(directory, **kwargs):
    networks, interp = manual_data()
    return cli.run_full(transform.load_eipa_dir(directory), networks, interp, GENERATED_AT, **kwargs)


def by_point(stations):
    return {p["id"]: (f["properties"], p) for f in stations["features"] for p in f["properties"]["points"]}


class SyntheticContractTest(unittest.TestCase):
    """Importer output on fixtures/eipa/synthetic == fixtures/site-data (contract for the frontend)."""

    def test_run_full_equals_site_data(self):
        outputs = run(h.SYNTHETIC)
        for name in SITE_FILES:
            with self.subTest(file=name):
                self.assertEqual(outputs[name], h.load(os.path.join(h.SITE, f"{name}.json")))

    def test_cli_equals_site_data(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stderr(io.StringIO()):
            code = cli.main(["--out", tmp, "--fixtures", h.SYNTHETIC, "--generated-at", GENERATED_AT])
            self.assertEqual(code, 0)
            for name in SITE_FILES:
                with self.subTest(file=name):
                    self.assertEqual(h.load(os.path.join(tmp, f"{name}.json")), h.load(os.path.join(h.SITE, f"{name}.json")))

    def test_deterministic(self):
        self.assertEqual(run(h.SYNTHETIC), run(h.SYNTHETIC))

    def test_suspended_station_left_out(self):
        outputs = run(h.SYNTHETIC)
        self.assertNotIn(1006, {f["properties"]["pool_id"] for f in outputs["stations"]["features"]})
        self.assertNotIn("3011", outputs["dynamic"]["points"])
        self.assertIn("suspended_stations", [w["code"] for w in outputs["quality"]["warnings"]])

    def test_far_station_is_separate_feature(self):
        features = {(f["properties"]["kind"], f["properties"]["id"]): f["properties"] for f in run(h.SYNTHETIC)["stations"]["features"]}
        self.assertEqual(features[("station", 2007)]["pool_id"], 1005)
        self.assertEqual(features[("station", 2007)]["station_ids"], [2007])
        self.assertEqual(features[("pool", 1005)]["station_ids"], [2006])

    def test_filters(self):
        q = run(h.SYNTHETIC)["quality"]
        self.assertEqual(q["filtered"]["non_electric_stations"], 2)
        self.assertEqual(q["filtered"]["points_without_electric_connector"], 2)
        self.assertEqual(q["filtered"]["orphans"], 1)
        self.assertEqual(q["filtered"]["prices_null"], 1)


class RealSampleTest(unittest.TestCase):
    """Real EIPA sample: outputs satisfy the contracts; D-016/D-017 rules on real records."""

    @classmethod
    def setUpClass(cls):
        cls.outputs = run(h.REAL)
        cls.points = by_point(cls.outputs["stations"])

    def test_quality_ok_and_invariants(self):
        self.assertTrue(self.outputs["quality"]["ok"], self.outputs["quality"]["blockers"])
        networks, interp = manual_data()
        self.assertEqual(quality.check_invariants(self.outputs, {n["id"] for n in networks["networks"]},
                                                  {r["id"] for r in interp["literal_rules"]}), [])

    def test_json_schema(self):
        validators = h.jsonschema_validators()
        from tools.check_schemas import schema_errors
        for name in SITE_FILES:
            with self.subTest(file=name):
                self.assertEqual(schema_errors(validators[name], self.outputs[name], name), [])

    def test_validate_site_data_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in SITE_FILES:
                cli.write_atomic(os.path.join(tmp, f"{name}.json"), cli.dumps(self.outputs[name]))
            report = validate.validate_data_dir(h.DATA, site_data=tmp)
        self.assertEqual(report.errors, [])

    def test_type2_socket_is_ac_even_with_only_dc_mode(self):
        # EKOEN 300506: CCS 180 kW + Type 2 socket 22 kW, charging_solutions only Mode4-DC.
        _, point = self.points[300506]
        self.assertEqual([(c["type"], c["current"]) for c in point["connectors"]], [("CCS2", "DC"), ("Type2", "AC")])
        self.assertEqual(point["max_power_kw"], {"AC": 22, "DC": 180})
        # Kaufland 319906: interface 10 (socket) 43 kW, only Mode4-DC -> AC (interface wins), conflict reported.
        self.assertEqual(self.points[319906][1]["currents"], ["AC"])
        warning = [w for w in self.outputs["quality"]["warnings"] if w["code"] == "connector_current_conflict"]
        self.assertEqual(len(warning), 1)
        self.assertTrue(warning[0]["message"].endswith(": 2."), warning[0]["message"])

    def test_tesla_without_charging_solutions(self):
        _, point = self.points[317312]
        currents = {(c["type"], c["power_kw"], c["current"]) for c in point["connectors"]}
        self.assertEqual(currents, {("CCS2", 250, "DC"), ("CCS2", 150, "DC"), ("Type2", 150, "DC")})
        self.assertEqual(point["currents"], ["DC"])
        # Tesla points with no connectors are skipped.
        self.assertNotIn(318217, self.points)

    def test_ambiguous_type2_cable_without_modes_is_ac_at_22kw(self):
        self.assertEqual(self.points[263055][1]["connectors"][0]["current"], "AC")

    def test_suspended_and_far_stations(self):
        features = self.outputs["stations"]["features"]
        self.assertNotIn(94905, {f["properties"]["pool_id"] for f in features})
        kinds = {(f["properties"]["kind"], f["properties"]["id"]) for f in features}
        self.assertIn(("station", 98357), kinds)       # 713 m from pool 83020
        self.assertNotIn(("station", 215266), kinds)   # 135 m from its pool

    def test_opening_hours_copied(self):
        props = [f["properties"] for f in self.outputs["stations"]["features"]]
        self.assertTrue(any(p["opening_hours"] == [] for p in props))
        hours = {(e["from"], e["to"]) for p in props for e in p["opening_hours"]}
        self.assertIn(("00:00", "23:59"), hours)
        self.assertTrue(all(p["closed_until"] is None for p in props))

    def test_prices(self):
        dyn = self.outputs["dynamic"]["points"]
        self.assertLessEqual(max(len(v["adhoc"]) for v in dyn.values()), 4)
        entries = [e for v in dyn.values() for e in v["adhoc"]]
        self.assertTrue(all(isinstance(e["price"], float) for e in entries))
        self.assertTrue(any(e.get("lit_rule") == "idle-fee-after-min" for e in entries))


class EnergyPriceParityTest(unittest.TestCase):
    """network_stats uses transform.eipa_energy_price — must equal the reference semantics."""

    def check_dir(self, directory):
        networks, interp_data = manual_data()
        outputs = cli.run_full(transform.load_eipa_dir(directory), networks, interp_data, GENERATED_AT)
        interp = transform.Interpretation(interp_data)
        checked = 0
        for feature in outputs["stations"]["features"]:
            props = feature["properties"]
            for point in props["points"]:
                ctx = {"pool_id": props["pool_id"], "network_id": props["network_id"],
                       "operator_id": props["operator_id"], "currents": point["currents"]}
                entries = outputs["dynamic"]["points"][str(point["id"])]["adhoc"]
                for cur in point["currents"]:
                    expected = ref.resolve_eipa_adhoc(ctx, cur, copy.deepcopy(entries), interp_data)
                    got = transform.eipa_energy_price(entries, cur, ctx, interp)
                    self.assertEqual(got, (expected["per_kwh"], ref.W_SUSPECT in expected["w_energy"]),
                                     f"punkt {point['id']} {cur}")
                    checked += 1
        return checked

    def test_synthetic_and_real(self):
        self.assertGreater(self.check_dir(h.SYNTHETIC), 40)
        self.assertGreater(self.check_dir(h.REAL), 100)

    def test_perf_sample(self):
        sys.path.insert(0, os.path.join(h.REPO, "fixtures", "eipa", "perf"))
        try:
            import generate as perf  # noqa: PLC0415
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
            perf.main(["--pools", "400", "--out", tmp, "--seed", "7"])
            self.assertGreater(self.check_dir(tmp), 500)


class UnitRulesTest(unittest.TestCase):
    def test_connector_current(self):
        cc = transform.connector_current
        self.assertEqual(cc(29, 50, {"AC"}), ("DC", True))
        self.assertEqual(cc(29, 50, set()), ("DC", False))
        self.assertEqual(cc(10, 22, {"DC"}), ("AC", True))
        self.assertEqual(cc(10, 22, {"AC", "DC"}), ("AC", False))
        self.assertEqual(cc(17, 150, {"AC"}), ("AC", False))      # one mode decides for ambiguous interfaces
        self.assertEqual(cc(17, 22, {"DC"}), ("DC", False))
        self.assertEqual(cc(17, 43, {"AC", "DC"}), ("AC", False))  # two modes: power
        self.assertEqual(cc(17, 44, {"AC", "DC"}), ("DC", False))
        self.assertEqual(cc(25, None, set()), ("AC", False))
        self.assertEqual(cc(None, 120, set()), ("DC", False))

    def test_point_types_and_unknown_interface(self):
        counters = transform.new_counters()
        out = transform.point_out({"id": 1, "charging_solutions": [{"mode": 6, "power": 22}],
                                   "connectors": [{"interfaces": [27], "power": "x", "cable_attached": "yes"},
                                                  {"interfaces": [], "power": 7.4, "cable_attached": False}]},
                                  {6: "Mode3-AC-3p"}, counters)
        self.assertEqual(out["connectors"], [{"type": "Other", "current": "AC", "power_kw": None, "cable_attached": None},
                                             {"type": "Other", "current": "AC", "power_kw": 7.4, "cable_attached": False}])
        self.assertEqual(out["max_power_kw"], {"AC": 7.4})
        self.assertIsNone(transform.point_out({"id": 2, "connectors": []}, {}, counters))

    def test_opening_hours(self):
        counters = transform.new_counters()
        hours = transform.opening_hours([
            {"weekday": 1, "from_time": "7:00", "to_time": "22:00:00"},
            {"weekday": 2, "from_time": "00:00", "to_time": "24:00"},
            {"weekday": 8, "from_time": "00:00", "to_time": "23:59"},
            {"weekday": 3, "from_time": "24:00", "to_time": "23:59"},
            {"weekday": 4, "from_time": None, "to_time": "23:59"},
            "x"], counters)
        self.assertEqual(hours, [{"weekday": 1, "from": "07:00", "to": "22:00"}, {"weekday": 2, "from": "00:00", "to": "24:00"}])
        self.assertEqual(counters["opening_hours_invalid"], 4)
        self.assertEqual(transform.opening_hours(None, counters), [])

    def test_text_and_address(self):
        counters = transform.new_counters()
        self.assertIsNone(transform.text("  ", 10))
        self.assertEqual(transform.text(" abc ", 10), "abc")
        self.assertEqual(transform.text("x" * 20, 10, counters), "x" * 9 + "…")
        self.assertEqual(counters["texts_truncated"], 1)
        self.assertEqual(transform.address({"street": "ul. Długa", "house_number": "4", "house_number_addition": "A",
                                            "postal_code": "80-827", "city": "Gdańsk"}), "ul. Długa 4A, 80-827 Gdańsk")
        self.assertEqual(transform.address({"street": "ul. Długa", "house_number": "4", "house_number_addition": "lok. 5",
                                            "city": "Gdańsk"}), "ul. Długa 4 lok. 5, Gdańsk")
        self.assertIsNone(transform.address({}))

    def test_prices_parsing_and_flags(self):
        _, interp_data = manual_data()
        interp = transform.Interpretation(interp_data)
        counters = transform.new_counters()
        now = transform.adhoc.parse_eipa_ts("2026-12-06T10:00:00+01:00")
        ctx = {"network_id": None, "operator_id": 9999}
        out = transform.adhoc_out([
            {"literal": "", "price": "2,50", "unit": "kWh", "ts": "2026-12-01T10:00:00+01:00"},
            {"literal": " ", "price": "0.10", "unit": "min", "ts": "2026-12-01T10:00:00+01:00"},
            {"literal": "", "price": "abc", "unit": "kWh", "ts": "2026-12-01T10:00:00+01:00"},
            {"literal": "", "price": "-1.00", "unit": "kWh", "ts": "2026-12-01T10:00:00+01:00"},
            {"literal": "", "price": "NaN", "unit": "kWh", "ts": "2026-12-01T10:00:00+01:00"},
            {"literal": "", "price": None, "unit": "kWh", "ts": "2026-12-01T10:00:00+01:00"},
            {"literal": "", "price": "9.00", "unit": "m3", "ts": "2026-12-01T10:00:00+01:00"},
        ], interp, ctx, now, counters)
        self.assertEqual([(e["price"], e["unit"], e["literal"], e["suspect"]) for e in out],
                         [(2.5, "kWh", None, False), (0.1, "min", None, False)])
        self.assertEqual((counters["prices_null"], counters["prices_other_unit"]), (4, 1))
        old = transform.adhoc_out([{"literal": "", "price": "7.00", "unit": "kWh", "ts": "2025-12-01T10:00:00+01:00"}],
                                  interp, ctx, now, counters)
        self.assertTrue(old[0]["suspect"])

    def test_status(self):
        self.assertEqual(transform._status({"status": {"availability": 1, "status": 0, "ts": "2026-12-06T10:00:00+01:00"}}),
                         (1, 0, "2026-12-06T09:00:00Z"))
        self.assertEqual(transform._status({"status": {"availability": 5, "status": 1, "ts": "bad"}}), (None, 1, None))
        self.assertEqual(transform._status({"status": {"availability": 1, "status": True}}), (None, None, None))
        self.assertEqual(transform._status({}), (None, None, None))

    def test_network_matcher(self):
        networks, _ = manual_data()
        matcher = transform.NetworkMatcher(networks)
        self.assertEqual(matcher.match(1850, "x"), "greenway")
        self.assertEqual(matcher.match(777, "Power Dot Sp. z o.o."), "powerdot")
        self.assertIsNone(matcher.match(12, "myORLEN sp. z o.o."))
        self.assertEqual(matcher.match(9, "ORLEN S.A."), "orlen")
        for op_id, name in ((1850, "x"), (777, "PowerDot"), (12, "myORLEN sp. z o.o."), (None, None)):
            self.assertEqual(matcher.match(op_id, name), validate.match_operator(networks, op_id, name))

    def test_pool_without_coordinates_and_invalid_records(self):
        files = transform.load_eipa_dir(h.SYNTHETIC)
        files = copy.deepcopy(files)
        files["pool"]["data"][0]["latitude"] = None
        files["pool"]["data"].append({"id": "x"})
        networks, interp = manual_data()
        outputs = cli.run_full(files, networks, interp, GENERATED_AT)
        codes = {w["code"] for w in outputs["quality"]["warnings"]}
        self.assertLessEqual({"pools_without_coordinates", "invalid_records"}, codes)
        self.assertNotIn(1001, {f["properties"]["pool_id"] for f in outputs["stations"]["features"]})
        self.assertTrue(outputs["quality"]["ok"])

    def test_long_texts_are_truncated_to_contract_limits(self):
        files = copy.deepcopy(transform.load_eipa_dir(h.SYNTHETIC))
        files["pool"]["data"][0]["name"] = "N" * 900
        files["pool"]["data"][0]["accessibility"] = "A" * 5000
        files["dynamic"]["data"][0]["prices"][0]["literal"] = "L" * 900
        networks, interp = manual_data()
        outputs = cli.run_full(files, networks, interp, GENERATED_AT)
        props = outputs["stations"]["features"][0]["properties"]
        self.assertEqual((len(props["name"]), len(props["directions"])), (500, 2000))
        self.assertTrue(outputs["quality"]["ok"], outputs["quality"]["blockers"])
        self.assertIn("texts_truncated", {w["code"] for w in outputs["quality"]["warnings"]})


if __name__ == "__main__":
    unittest.main()

"""fixtures/pricing-cases.json is consistent: every expected value follows from the rules
(tools/pricing_reference.py) and the required topics of PLAN §5 are covered."""

import unittest

from importer import validate
from importer.tests import helpers as h
from tools import pricing_reference as ref

REQUIRED_TOPICS = {
    "power_boundary", "equal_specificity_disjoint", "equal_specificity_tie", "no_adhoc_price", "uninterpreted_time_fee",
    "free_window_midnight", "increment_min", "cap_pln", "tariff_not_valid", "break_even_null", "break_even",
    "network_median", "pool_ids", "connector_types", "percent_of_tariff", "percent_of_tariff_chain", "adhoc_override",
    "kwh_range", "variant_strategy", "literal_rule", "session_fee", "min_session_cost", "suspect", "minutes_estimate",
    "inherit", "ignore", "own_stations_only", "percent_of_adhoc", "adhoc_plus", "discount_cap", "included_kwh",
}


class PricingCasesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = h.load(h.PRICING_CASES)

    def test_expected_values_match_reference(self):
        for case in self.doc["cases"]:
            with self.subTest(case=case["id"]):
                actual = ref.run_case(self.doc["shared"], case)
                self.assertEqual(ref.diff(case["expected"], actual), [])

    def test_topics_covered(self):
        covered = {topic for case in self.doc["cases"] for topic in case["covers"]}
        self.assertEqual(REQUIRED_TOPICS - covered, set())

    def test_power_boundaries(self):
        powers = {case["input"]["connector"]["power_kw"] for case in self.doc["cases"] if "power_boundary" in case["covers"]}
        self.assertEqual(powers, {49.9, 50, 150})

    def test_embedded_data_valid(self):
        report = validate.Report()
        validate.check_pricing_cases(report, self.doc)
        self.assertEqual(report.errors, [])

    def test_ids_unique_and_references_exist(self):
        ids = [case["id"] for case in self.doc["cases"]]
        self.assertEqual(len(ids), len(set(ids)))
        tariff_ids = {t["id"] for t in self.doc["shared"]["tariffs"]} | {"adhoc"}
        for case in self.doc["cases"]:
            local = {t["id"] for t in case.get("tariffs") or []}
            inp = case["input"]
            for key in ("tariff_id", "subscription_id", "baseline_id"):
                if key in inp:
                    self.assertIn(inp[key], tariff_ids | local, f"{case['id']}: {key}")

    def test_reference_detects_wrong_expectation(self):
        case = dict(self.doc["cases"][0])
        case["expected"] = {"price": dict(case["expected"]["price"], per_kwh=9.99), "session_cost": case["expected"]["session_cost"]}
        self.assertTrue(ref.diff(case["expected"], ref.run_case(self.doc["shared"], case)))


if __name__ == "__main__":
    unittest.main()

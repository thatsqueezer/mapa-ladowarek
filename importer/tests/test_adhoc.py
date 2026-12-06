"""importer/adhoc.py: current price selection and literal matching (PLAN §4.5)."""

import unittest

from importer import adhoc


def p(price, ts, unit="kWh", literal=""):
    return {"literal": literal, "price": price, "unit": unit, "ts": ts}


class CurrentPriceTest(unittest.TestCase):
    def test_hourly_history_keeps_latest(self):
        prices = [p("2.50", "2024-02-02T16:02:09+01:00", literal="02.02.2024")]
        prices += [p("2.50", f"2026-07-19T{h:02d}:30:55+02:00") for h in range(10, 21)]
        self.assertEqual(adhoc.select_current_prices(prices), [prices[-1]])

    def test_group_within_window_and_dedupe(self):
        prices = [p("2.69", "2026-12-04T23:29:54+01:00"), p("0.40", "2026-12-04T23:29:56+01:00", "min"),
                  p("2.69", "2026-12-04T23:29:55+01:00"), p("2.60", "2026-12-04T23:27:00+01:00")]
        got = adhoc.select_current_prices(prices)
        self.assertEqual([(e["price"], e["unit"]) for e in got], [("2.69", "kWh"), ("0.40", "min")])
        self.assertEqual(got[0]["ts"], "2026-12-04T23:29:55+01:00", "duplikat zostaje z najnowszym ts")

    def test_offsets_compared_as_instants(self):
        prices = [p("2.20", "2026-09-24T00:00:00+02:00"), p("2.40", "2026-09-23T23:30:00+00:00")]
        self.assertEqual([e["price"] for e in adhoc.select_current_prices(prices)], ["2.40"])

    def test_tesla_identical_entries(self):
        prices = [p("2.35", "2024-04-12T00:00:00+02:00")] * 25 + [p("2.40", "2026-11-06T00:00:00+01:00")] * 3
        self.assertEqual(adhoc.select_current_prices(prices), [p("2.40", "2026-11-06T00:00:00+01:00")])

    def test_per_unit_mode(self):
        prices = [p("1.75", "2026-01-16T09:46:24+01:00"), p("0.09", "2024-07-04T10:38:07+02:00", "min", "8:00-20:00"),
                  p("0.09", "2024-07-04T10:38:07+02:00", "min", "20:00-8:00 max. 16.20 zł")]
        self.assertEqual(len(adhoc.select_current_prices(prices)), 1)
        self.assertEqual(len(adhoc.select_current_prices(prices, "latest_group_per_unit")), 3)

    def test_unknown_mode(self):
        with self.assertRaises(ValueError):
            adhoc.select_current_prices([], "newest")

    def test_settings_override(self):
        interp = {"current_price": {"mode": "latest_group", "window_s": 60, "overrides": [
            {"id": "a", "network_id": "*", "operator_ids": [408], "mode": "latest_group_per_unit"}]}}
        self.assertEqual(adhoc.current_price_settings(interp, None, 408), ("latest_group_per_unit", 60))
        self.assertEqual(adhoc.current_price_settings(interp, "greenway", 1834), ("latest_group", 60))


class LiteralTest(unittest.TestCase):
    RULES = [
        {"id": "info", "network_id": "*", "operator_ids": None, "units": ["kWh"], "pattern": "^See operator", "flags": "i"},
        {"id": "pd-idle", "network_id": "powerdot", "operator_ids": None, "units": ["kWh"],
         "pattern": r"^(?P<per_min>\d+(?:[.,]\d+)?) ?zł/min \(naliczany po (?P<from_min>\d+) min\),?$", "flags": "i"},
        {"id": "ekoen", "network_id": "*", "operator_ids": [237], "units": ["kWh"],
         "pattern": r"^(?P<per_hour>\d+(?:[.,]\d+)?) zł/h", "flags": ""},
        {"id": "min-amount", "network_id": "*", "operator_ids": None, "units": ["kWh", "min", None],
         "pattern": r"kwota sesji: (?P<amount>\d+(?:[.,]\d+)?) zł", "flags": "i"},
    ]

    def test_params_and_scope(self):
        self.assertEqual(adhoc.match_literal(self.RULES, " 0.50 zł/min (naliczany po 75 min), ", "kWh", "powerdot", 233),
                         ("pd-idle", {"per_min": 0.5, "from_min": 75.0}))
        self.assertEqual(adhoc.match_literal(self.RULES, "0.50 zł/min (naliczany po 75 min)", "kWh", "greenway", 1834), (None, None))
        self.assertEqual(adhoc.match_literal(self.RULES, "0.50 zł/min (naliczany po 75 min)", "min", "powerdot", 233), (None, None))

    def test_per_hour_and_decimal_comma(self):
        self.assertEqual(adhoc.match_literal(self.RULES, "60.00 zł/h parkowania", "kWh", None, 237), ("ekoen", {"per_min": 1.0}))
        self.assertEqual(adhoc.match_literal(self.RULES, "Minimalna kwota sesji: 2,00 zł", None, None, 1), ("min-amount", {"amount": 2.0}))

    def test_first_rule_wins_and_empty_literal(self):
        self.assertEqual(adhoc.match_literal(self.RULES, "see operator's website", "kWh", None, 1), ("info", {}))
        self.assertEqual(adhoc.match_literal(self.RULES, "", "kWh", None, 1), (None, None))
        self.assertEqual(adhoc.match_literal(self.RULES, None, "kWh", None, 1), (None, None))

    def test_compile_errors(self):
        for pattern, flags, text in [("(?i)x", "", "flagi"), ("a(", "", "niepoprawne"), ("x", "gi", "flaga")]:
            with self.subTest(pattern=pattern), self.assertRaises(ValueError) as ctx:
                adhoc.compile_pattern(pattern, flags)
            self.assertIn(text, str(ctx.exception))

    def test_to_utc(self):
        self.assertEqual(adhoc.to_utc_z("2026-12-06T10:35:03+01:00"), "2026-12-06T09:35:03Z")


if __name__ == "__main__":
    unittest.main()

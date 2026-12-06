"""Reference implementation of the pricing semantics (docs/PLAN.md §4.5, §4.6, §5).

Test-only (WP1): it exists to check that every expected value in
fixtures/pricing-cases.json follows from the written rules. The production
engine is web/pricing.js (WP4); this file is its executable specification,
not a runtime dependency. Standard library only.

Input shapes follow fixtures/pricing-cases.json ("conventions" there).
"""

import datetime as dt
import math
from zoneinfo import ZoneInfo

WARSAW = ZoneInfo("Europe/Warsaw")
EPS = 1e-9
K_DEFAULT = {"DC": 1.25, "AC": 1.05}

# Warning categories: "energy" warnings travel with the ad hoc kWh price,
# "fees" warnings with inherited ad hoc time fees.
W_MULTIPLE = "adhoc_multiple_kwh_prices"
W_SUSPECT = "adhoc_suspect"
W_LIT_UNINTERPRETED = "adhoc_literal_uninterpreted"
W_LIT_UNKNOWN_RULE = "adhoc_literal_rule_unknown"
W_UNKNOWN_UNIT = "adhoc_unknown_unit"
W_VARIANT_APPLIED = "adhoc_variant_strategy_applied"
W_VARIANT_FEES = "adhoc_variant_fees_ambiguous"
W_OVERRIDDEN = "adhoc_overridden"
W_TIE = "rule_specificity_tie"

R_NOT_VALID = "tariff_not_valid"
R_NO_RULE = "no_matching_rule"
R_NO_ADHOC = "no_adhoc_price"
R_BASE = "base_tariff_unavailable"
R_UNINTERPRETED = "adhoc_time_fee_uninterpreted"


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def local_date(now_utc):
    value = dt.datetime.fromisoformat(now_utc.replace("Z", "+00:00"))
    return value.astimezone(WARSAW).date()


def tariff_valid(tariff, now_utc):
    today = local_date(now_utc)
    start = dt.date.fromisoformat(tariff["valid_from"])
    end = dt.date.fromisoformat(tariff["valid_to"]) if tariff.get("valid_to") else None
    return start <= today and (end is None or today <= end)


def specificity(match):
    return (
        16 * (match.get("pool_ids") is not None)
        + 8 * (match.get("networks") != "*")
        + 4 * (match.get("current", "any") != "any")
        + 2 * (match.get("connector_types") is not None)
        + 1 * (match.get("power_kw_min") is not None or match.get("power_kw_max") is not None)
    )


def is_own_station(ctx, networks_by_id):
    if ctx.get("virtual"):
        return True
    net = networks_by_id.get(ctx.get("network_id"))
    return bool(net) and ctx.get("operator_id") in net.get("own_operator_ids", [])


def rule_matches(match, ctx, current, connector, networks_by_id):
    networks = match["networks"]
    if networks != "*" and ctx.get("network_id") not in networks:
        return False
    if match.get("own_stations_only") and not is_own_station(ctx, networks_by_id):
        return False
    if match.get("current", "any") not in ("any", current):
        return False
    pool_id = ctx.get("pool_id")
    if match.get("pool_ids") is not None and pool_id not in match["pool_ids"]:
        return False
    if pool_id is not None and pool_id in (match.get("exclude_pool_ids") or []):
        return False
    if match.get("connector_types") is not None:
        if connector is None or connector.get("type") not in match["connector_types"]:
            return False
    low, high = match.get("power_kw_min"), match.get("power_kw_max")
    if low is not None or high is not None:
        power = connector.get("power_kw") if connector else None
        if power is None:
            return False
        if low is not None and power < low:
            return False
        if high is not None and power >= high:
            return False
    return True


def select_rule(tariff, ctx, current, connector, networks_by_id):
    """Most specific matching rule; ties (invalid data) -> first in file order + warning."""
    best, best_spec, tie = None, -1, False
    for rule in tariff["rules"]:
        if not rule_matches(rule["match"], ctx, current, connector, networks_by_id):
            continue
        spec = specificity(rule["match"])
        if spec > best_spec:
            best, best_spec, tie = rule, spec, False
        elif spec == best_spec:
            tie = True
    return best, tie


def scope_matches(rule, ctx):
    if rule.get("network_id", "*") != "*" and rule["network_id"] != ctx.get("network_id"):
        return False
    ops = rule.get("operator_ids")
    return ops is None or ctx.get("operator_id") in ops


def scope_rank(rule):
    return 4 * (rule.get("operator_ids") is not None) + 2 * (rule.get("network_id", "*") != "*")


def tariff_fee(fee, source):
    out = {key: fee.get(key) for key in ("kind", "per_min", "from_min", "to_min", "clock", "increment_min", "cap_pln")}
    out["free_windows"] = list(fee.get("free_windows") or [])
    out["source"] = source
    return out


def effect_fee(effect, params, entry_price):
    return {
        "kind": effect["kind"],
        "per_min": params["per_min"] if "per_min" in params else entry_price,
        "from_min": params["from_min"] if "from_min" in params else effect.get("from_min", 0),
        "to_min": params["to_min"] if "to_min" in params else effect.get("to_min"),
        "clock": effect.get("clock", "session_start"),
        "increment_min": effect.get("increment_min", 1),
        "cap_pln": params["cap_pln"] if "cap_pln" in params else effect.get("cap_pln"),
        "free_windows": list(effect.get("free_windows") or []),
        "source": "adhoc",
    }


def min_rule_fee(ctx, current, price, interpretation):
    """Interpret a plain unit=min entry with `rules` (most specific) or default."""
    best, best_rank = None, -1
    for rule in interpretation.get("rules", []):
        if not scope_matches(rule, ctx) or rule.get("current", "any") not in ("any", current):
            continue
        rank = scope_rank(rule) + (rule.get("current", "any") != "any")
        if rank > best_rank:
            best, best_rank = rule, rank
    if best is None or best.get("as") == "unknown":
        return None
    return {
        "kind": best["as"],
        "per_min": price,
        "from_min": best["from_min"],
        "to_min": best.get("to_min"),
        "clock": best["clock"],
        "increment_min": best["increment_min"],
        "cap_pln": best.get("cap_pln"),
        "free_windows": list(best.get("free_windows") or []),
        "source": "adhoc",
    }


def variant_strategy(ctx, interpretation):
    best, best_rank = None, -1
    for item in interpretation.get("kwh_variants", []):
        if scope_matches(item, ctx) and scope_rank(item) > best_rank:
            best, best_rank = item, scope_rank(item)
    return best["strategy"] if best else "range"


# --------------------------------------------------------------------------
# ad hoc (EIPA) resolution
# --------------------------------------------------------------------------

def resolve_eipa_adhoc(ctx, current, entries, interpretation):
    lit_rules = {rule["id"]: rule for rule in interpretation.get("literal_rules", [])}
    energy, plain_fees, sessions, minimums = [], [], [], []
    w_energy, w_fees = set(), set()
    for entry in entries:
        effect = None
        rule_id = entry.get("lit_rule")
        if rule_id is not None:
            if rule_id in lit_rules:
                effect = lit_rules[rule_id]["effect"]
            else:
                w_energy.add(W_LIT_UNKNOWN_RULE)
        params = entry.get("params") or {}
        etype = effect["type"] if effect else None
        ecur = effect.get("current") if effect else None
        if etype == "ignore":
            continue
        if etype == "session_fee":
            sessions.append({"amount": params.get("amount", entry["price"]), "current": ecur, "suspect": entry["suspect"]})
            continue
        if etype == "min_session_cost":
            minimums.append({"amount": params.get("amount", entry["price"]), "current": ecur, "suspect": entry["suspect"]})
            continue
        unit = entry.get("unit")
        if unit == "kWh":
            comp = {"price": entry["price"], "current": ecur, "suspect": entry["suspect"], "fees": []}
            if etype == "time_fee":
                comp["fees"].append(effect_fee(effect, params, None))
            if effect is None and rule_id is None and entry.get("literal"):
                w_energy.add(W_LIT_UNINTERPRETED)
            energy.append(comp)
        elif unit == "min":
            if etype == "time_fee":
                plain_fees.append({"fee": effect_fee(effect, params, entry["price"]), "current": ecur, "suspect": entry["suspect"]})
            else:
                plain_fees.append({"fee": "rules", "price": entry["price"], "current": None, "suspect": entry["suspect"]})
        else:
            w_energy.add(W_UNKNOWN_UNIT)

    # Variant strategy (before filtering by current).
    if variant_strategy(ctx, interpretation) == "lower_ac_higher_dc":
        currents = set(ctx.get("currents") or [])
        if {"AC", "DC"} <= currents and len(energy) == 2 and all(c["current"] is None for c in energy):
            low, high = sorted(energy, key=lambda c: c["price"])
            if low["price"] != high["price"]:
                low["current"], high["current"] = "AC", "DC"
                w_energy.add(W_VARIANT_APPLIED)

    mine = [c for c in energy if c["current"] in (None, current)]
    prices = sorted({c["price"] for c in mine})
    per_kwh = rng = None
    if len(prices) == 1:
        per_kwh = prices[0]
    elif len(prices) > 1:
        rng = {"min": prices[0], "max": prices[-1]}
        w_energy.add(W_MULTIPLE)
    if any(c["suspect"] for c in mine):
        w_energy.add(W_SUSPECT)

    fees, unknown = [], False
    if mine:
        fee_lists = [c["fees"] for c in mine]
        if all(f == fee_lists[0] for f in fee_lists):
            fees.extend(fee_lists[0])
        elif any(fee_lists):
            w_fees.add(W_VARIANT_FEES)
    for item in plain_fees:
        if item["current"] not in (None, current):
            continue
        fee = item["fee"]
        if fee == "rules":
            fee = min_rule_fee(ctx, current, item["price"], interpretation)
        if fee is None or fee["per_min"] is None:
            unknown = True
            continue
        fees.append(fee)
        if item["suspect"]:
            w_fees.add(W_SUSPECT)
    # Defensive: a time fee pinned to a kWh price without a rate (validate.py rejects such rules).
    if any(fee["per_min"] is None for fee in fees):
        fees = [fee for fee in fees if fee["per_min"] is not None]
        unknown = True

    my_sessions = [s for s in sessions if s["current"] in (None, current)]
    my_minimums = [m for m in minimums if m["current"] in (None, current)]
    if any(s["suspect"] for s in my_sessions + my_minimums):
        w_energy.add(W_SUSPECT)
    return {
        "has_price": per_kwh is not None or rng is not None,
        "per_kwh": per_kwh,
        "per_kwh_range": rng,
        "fees": fees,
        "unknown_fee": unknown,
        "session_fee": sum(s["amount"] for s in my_sessions),
        "min_session_cost": max((m["amount"] for m in my_minimums), default=None),
        "w_energy": w_energy,
        "w_fees": w_fees,
        "overridden": False,
    }


def find_override(ctx, current, connector, opts):
    for tariff in opts["tariffs"]:
        if tariff["kind"] != "adhoc_override" or not tariff_valid(tariff, opts["now"]):
            continue
        rule, _ = select_rule(tariff, ctx, current, connector, opts["networks_by_id"])
        if rule is not None:
            return tariff, rule
    return None, None


def resolve_adhoc_base(ctx, current, connector, entries, opts):
    """Ad hoc base price for a point: adhoc_override if one applies, else EIPA."""
    eipa = resolve_eipa_adhoc(ctx, current, entries, opts["interpretation"])
    _, rule = find_override(ctx, current, connector, opts)
    if rule is None:
        return eipa
    fees = [tariff_fee(f, "tariff") for f in rule["time_fees"]]
    w_fees = set()
    unknown = False
    if rule["adhoc_time_fees"] == "inherit":
        fees += eipa["fees"]
        w_fees = eipa["w_fees"]
        unknown = eipa["unknown_fee"]
    return {
        "has_price": True,
        "per_kwh": rule["energy"]["value"],
        "per_kwh_range": None,
        "fees": fees,
        "unknown_fee": unknown,
        "session_fee": rule["session_fee"],
        "min_session_cost": None,
        "w_energy": {W_OVERRIDDEN},
        "w_fees": w_fees,
        "overridden": True,
        "override_rule_id": rule["id"],
    }


# --------------------------------------------------------------------------
# public API (mirrors PLAN §5)
# --------------------------------------------------------------------------

def unavailable(reason, rule_id=None):
    return {
        "available": False, "per_kwh": None, "per_kwh_range": None, "time_fees": [],
        "session_fee": None, "min_session_cost": None, "rule_id": rule_id, "reason": reason, "warnings": [],
    }


def price_for_point(ctx, current, connector, entries, tariff_id, opts, _stack=()):
    if tariff_id == "adhoc":
        base = resolve_adhoc_base(ctx, current, connector, entries, opts)
        if not base["has_price"]:
            return unavailable(R_NO_ADHOC)
        return {
            "available": True,
            "per_kwh": base["per_kwh"],
            "per_kwh_range": base["per_kwh_range"],
            "time_fees": base["fees"],
            "session_fee": base["session_fee"],
            "min_session_cost": base["min_session_cost"],
            "rule_id": base.get("override_rule_id"),
            "reason": R_UNINTERPRETED if base["unknown_fee"] else None,
            "warnings": sorted(base["w_energy"] | base["w_fees"]),
        }

    tariff = opts["tariffs_by_id"][tariff_id]
    if not tariff_valid(tariff, opts["now"]):
        return unavailable(R_NOT_VALID)
    rule, tie = select_rule(tariff, ctx, current, connector, opts["networks_by_id"])
    if rule is None:
        return unavailable(R_NO_RULE)
    warnings = {W_TIE} if tie else set()
    energy = rule["energy"]
    etype = energy["type"]
    uses_adhoc_energy = etype in ("same_as_adhoc", "percent_of_adhoc", "adhoc_plus")
    inherit = rule["adhoc_time_fees"] == "inherit"
    base = resolve_adhoc_base(ctx, current, connector, entries, opts) if (uses_adhoc_energy or inherit) else None

    per_kwh = rng = None
    if etype == "fixed_per_kwh":
        per_kwh = energy["value"]
    elif uses_adhoc_energy:
        if not base["has_price"]:
            return unavailable(R_NO_ADHOC, rule["id"])
        if etype == "same_as_adhoc":
            transform = lambda p: p  # noqa: E731
        elif etype == "percent_of_adhoc":
            transform = lambda p: p * (1 + energy["value"] / 100)  # noqa: E731
        else:
            def transform(p):
                value = p + energy["value"]
                if energy.get("min") is not None:
                    value = max(value, energy["min"])
                if energy.get("max") is not None:
                    value = min(value, energy["max"])
                return value
        if base["per_kwh"] is not None:
            per_kwh = transform(base["per_kwh"])
        else:
            rng = {"min": transform(base["per_kwh_range"]["min"]), "max": transform(base["per_kwh_range"]["max"])}
        warnings |= base["w_energy"]
    elif etype == "percent_of_tariff":
        base_id = energy["base_tariff"]
        # A cycle (validation error, WP1) or a missing base tariff makes the
        # tariff unavailable instead of raising (D-023).
        if base_id in _stack + (tariff_id,) or (base_id != "adhoc" and base_id not in opts["tariffs_by_id"]):
            return unavailable(R_BASE, rule["id"])
        sub = price_for_point(ctx, current, connector, entries, base_id, opts, _stack + (tariff_id,))
        if not sub["available"]:
            return unavailable(R_BASE, rule["id"])
        factor = 1 + energy["value"] / 100
        if sub["per_kwh"] is not None:
            per_kwh = sub["per_kwh"] * factor
        else:
            rng = {"min": sub["per_kwh_range"]["min"] * factor, "max": sub["per_kwh_range"]["max"] * factor}
        warnings |= set(sub["warnings"])

    fees = [tariff_fee(f, "tariff") for f in rule["time_fees"]]
    reason = None
    if inherit:
        fees += base["fees"]
        warnings |= base["w_fees"]
        if base["unknown_fee"]:
            reason = R_UNINTERPRETED
    return {
        "available": True,
        "per_kwh": per_kwh,
        "per_kwh_range": rng,
        "time_fees": fees,
        "session_fee": rule["session_fee"],
        "min_session_cost": None,
        "rule_id": rule["id"],
        "reason": reason,
        "warnings": sorted(warnings),
    }


def estimate_minutes(kwh, connector_power_kw, car_power_kw, current, k=None):
    factor = K_DEFAULT[current] if k is None else k
    return kwh / min(connector_power_kw, car_power_kw) * 60 * factor


def _parse_local(text):
    value = dt.datetime.fromisoformat(text)
    if value.tzinfo is not None:
        raise ValueError(f"start_local musi być czasem lokalnym bez strefy: {text!r}")
    return value


def _local_to_epoch_min(naive):
    """Warsaw wall clock -> real time in epoch minutes (fold=0: an ambiguous
    autumn time is its first occurrence, a non-existent spring time uses the
    offset from before the change)."""
    return naive.replace(tzinfo=WARSAW).timestamp() / 60


def _epoch_min_to_local_date(minutes):
    return dt.datetime.fromtimestamp(minutes * 60, WARSAW).date()


def _minutes_in_windows(start_local, offset_from, offset_to, windows):
    """Real minutes of [start+offset_from, start+offset_to) whose Warsaw
    wall-clock time falls into any window. Windows are HH:MM-HH:MM, may cross
    midnight; minutes are real elapsed time, so DST changes count (D-023)."""
    if offset_to <= offset_from or not windows:
        return 0.0
    start = _local_to_epoch_min(start_local)
    abs_from = start + offset_from
    abs_to = start + offset_to
    day = _epoch_min_to_local_date(abs_from) - dt.timedelta(days=1)
    last_day = _epoch_min_to_local_date(abs_to)
    intervals = []
    while day <= last_day:
        midnight = dt.datetime.combine(day, dt.time())
        for window in windows:
            h1, m1 = map(int, window["from"].split(":"))
            h2, m2 = map(int, window["to"].split(":"))
            w_start = midnight + dt.timedelta(hours=h1, minutes=m1)
            w_end = midnight + dt.timedelta(hours=h2, minutes=m2)
            if w_end <= w_start:
                w_end += dt.timedelta(days=1)
            a, b = _local_to_epoch_min(w_start), _local_to_epoch_min(w_end)
            if b > a:
                intervals.append((a, b))
        day += dt.timedelta(days=1)
    intervals.sort()
    merged = []
    for a, b in intervals:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    total = 0.0
    for a, b in merged:
        lo, hi = max(a, abs_from), min(b, abs_to)
        if hi > lo:
            total += hi - lo
    return total


def fee_cost(fee, minutes, start_local):
    if fee["clock"] == "charging_end":
        return 0.0  # session model: the car leaves when charging ends
    end = minutes if fee.get("to_min") is None else min(minutes, fee["to_min"])
    span = max(0.0, end - fee["from_min"])
    if span <= 0:
        return 0.0
    free = 0.0
    if fee.get("free_windows"):
        free = _minutes_in_windows(_parse_local(start_local), fee["from_min"], end, fee["free_windows"])
    billable = span - free
    if billable <= EPS:
        return 0.0
    increments = math.ceil(billable / fee["increment_min"] - EPS)
    cost = increments * fee["increment_min"] * fee["per_min"]
    if fee.get("cap_pln") is not None:
        cost = min(cost, fee["cap_pln"])
    return cost


def session_cost(price, kwh, minutes, start_local=None):
    if not price["available"] or price["per_kwh"] is None:
        return None
    total = kwh * price["per_kwh"] + (price["session_fee"] or 0)
    for fee in price["time_fees"]:
        total += fee_cost(fee, minutes, start_local)
    if price.get("min_session_cost") is not None:
        total = max(total, price["min_session_cost"])
    return total


def break_even(subscription_id, baseline_id, context, opts):
    sub = opts["tariffs_by_id"][subscription_id]
    if "network_median" in context:
        med = context["network_median"]
        ctx = {"virtual": True, "network_id": med["network_id"], "operator_id": None, "pool_id": None,
               "currents": [med["current"]]}
        entries = [{"price": med["median_per_kwh"], "unit": "kWh", "literal": None, "ts": "1970-01-01T00:00:00Z", "suspect": False}]
        if baseline_id == "adhoc":
            base_price = med["median_per_kwh"]
        else:  # another tariff as the baseline: priced on the same virtual point (D-023)
            base_price = price_for_point(ctx, med["current"], None, entries, baseline_id, opts)["per_kwh"]
        sub_price = price_for_point(ctx, med["current"], None, entries, subscription_id, opts)["per_kwh"]
    else:
        ctx, current, connector, entries = context["ctx"], context["current"], context["connector"], context["adhoc"]
        base_price = price_for_point(ctx, current, connector, entries, baseline_id, opts)["per_kwh"]
        sub_price = price_for_point(ctx, current, connector, entries, subscription_id, opts)["per_kwh"]
    if base_price is None or sub_price is None:
        return None
    fee, b, s = sub["monthly_fee"], base_price, sub_price
    included, cap = sub.get("included_kwh"), sub.get("discount_cap_kwh")
    if included is not None:
        if b <= 0:
            return None
        if fee <= included * b:
            return fee / b
        if b > s:
            return (fee - included * s) / (b - s)
        return None
    if b <= s:
        return None
    energy = fee / (b - s)
    if cap is not None and energy > cap:
        return None
    return energy


# --------------------------------------------------------------------------
# running fixtures/pricing-cases.json
# --------------------------------------------------------------------------

def build_opts(shared, case):
    tariffs = list(shared["tariffs"]) + list(case.get("tariffs") or [])
    return {
        "now": case["input"].get("now"),
        "interpretation": shared["interpretation"],
        "tariffs": tariffs,
        "tariffs_by_id": {t["id"]: t for t in tariffs},
        "networks_by_id": {n["id"]: n for n in shared["networks"]},
    }


def point_ctx(inp):
    pool = inp["pool"]
    return {"pool_id": pool["pool_id"], "network_id": pool["network_id"], "operator_id": pool["operator_id"],
            "currents": inp["point"]["currents"]}


def run_case(shared, case):
    """Compute the actual result of a case in the same shape as case["expected"]."""
    inp = case["input"]
    opts = build_opts(shared, case)
    if case["call"] == "breakEvenKwhPerMonth":
        context = inp["context"]
        if "network_median" not in context:
            context = {"ctx": point_ctx(context), "current": context["current"],
                       "connector": context["connector"], "adhoc": context["adhoc"]}
        return {"break_even_kwh": break_even(inp["subscription_id"], inp["baseline_id"], context, opts)}
    ctx = point_ctx(inp)
    result = {"price": price_for_point(ctx, inp["current"], inp["connector"], inp["adhoc"], inp["tariff_id"], opts)}
    session = inp.get("session")
    if session is not None:
        minutes = session.get("minutes")
        if minutes is None:
            minutes = estimate_minutes(session["kwh"], inp["connector"]["power_kw"], session["car_power_kw"],
                                       inp["current"], session.get("k"))
            result["minutes"] = minutes
        result["session_cost"] = session_cost(result["price"], session["kwh"], minutes, session.get("start_local"))
    return result


def diff(expected, actual, path="expected", tol=1e-9):
    """List of human-readable differences (numbers compared with tolerance)."""
    out = []
    if isinstance(expected, bool) or isinstance(actual, bool) or expected is None or actual is None:
        if expected != actual:
            out.append(f"{path}: oczekiwano {expected!r}, wyliczono {actual!r}")
        return out
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        if abs(expected - actual) > tol * max(1.0, abs(expected)):
            out.append(f"{path}: oczekiwano {expected!r}, wyliczono {actual!r}")
        return out
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in actual:
                out.append(f"{path}.{key}: brak w wyniku")
            elif key not in expected:
                out.append(f"{path}.{key}: nieoczekiwane pole ({actual[key]!r})")
            else:
                out.extend(diff(expected[key], actual[key], f"{path}.{key}", tol))
        return out
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{path}: długość {len(expected)} ≠ {len(actual)} (wyliczono {actual!r})"]
        for index, (a, b) in enumerate(zip(expected, actual)):
            out.extend(diff(a, b, f"{path}[{index}]", tol))
        return out
    if expected != actual:
        out.append(f"{path}: oczekiwano {expected!r}, wyliczono {actual!r}")
    return out


def main(argv=None):
    """CLI for the JS parity test (web/tests/pricing-parity.test.js):
    reads {"shared": ..., "cases": [...]} (pricing-cases format, without
    "expected") from stdin and prints the list of run_case results as JSON."""
    import json
    import sys

    doc = json.load(sys.stdin)
    results = [run_case(doc["shared"], case) for case in doc["cases"]]
    json.dump(results, sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

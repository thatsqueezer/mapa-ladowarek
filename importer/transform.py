"""Transform raw EIPA files into the output contracts (docs/PLAN.md §4.2, §4.3, §6 WP2).

Outputs: stations.json (§4.2), dynamic.json (§4.3), meta.json and
network_stats.json (schemas/*.schema.json). quality.json is built by
importer/quality.py from the same intermediate results.

Rules (README importera, docs/DECISIONS.md D-016, D-017 and the WP2 entries):

* only stations with `type == "E"`; suspended stations (`suspended: true`) are
  left out and reported; points without a connector are skipped and counted;
* one Feature per pool (pool coordinates); a station whose own coordinates
  are more than SEPARATE_STATION_M from its pool becomes its own Feature
  (`kind: "station"`, `id` = station id);
* current per connector: connector interfaces that exist only for one current
  decide it (CCS, CHAdeMO, … = DC; Type 2 socket, Type 1, domestic, … = AC);
  for the other ones (Type 2 with a cable, Tesla, …) the point's
  `charging_solutions[].mode` → dictionary `charging_mode` decides when it
  names exactly one current; otherwise power > AC_MAX_POWER_KW = DC;
* `network_id` per §4.4 (operator ids first, then name patterns);
* the current ad hoc price and `lit_rule`/`params` per §4.5 via importer/adhoc.py.

Standard library only; deterministic for given inputs and `generated_at`.
"""

import datetime as dt
import json
import math
import os
import re
import statistics

from importer import adhoc, config

SOURCE = "EIPA (UDT)"

# EIPA connector_interface id -> output connector type (D-016).
INTERFACE_TYPE = {29: "CCS2", 30: "CCS1", 11: "CHAdeMO", 10: "Type2", 17: "Type2", 19: "Type1", 20: "Type1",
                  25: "Tesla", 21: "IEC309", 22: "IEC309", 35: "IEC309", 36: "MCS"}
INTERFACE_TYPE.update({i: "Domestic" for i in (1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14)})

# Interfaces that physically carry only one current (WP2 correction of D-016).
DC_ONLY_INTERFACES = frozenset({11, 29, 30, 32, 35, 36})      # CHAdeMO, CCS2, CCS1, GB/T DC, IEC 309 DC, MCS
AC_ONLY_INTERFACES = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 14, 18, 19, 20, 21, 22, 23, 24, 31})
# Everything else (17 Type 2 with cable, 25 Tesla, 26 Avcon, …) is ambiguous.

PRICE_UNITS = ("kWh", "min", None)
NON_RANGE_EFFECTS = ("session_fee", "min_session_cost", "ignore")

_HHMM = re.compile(r"^(\d{1,2}):(\d{2})(?::\d{2})?$")

COUNTER_KEYS = (
    # quality.json "filtered"
    "non_electric_stations", "points_without_electric_connector", "prices_null", "prices_other_unit",
    "prices_history_dropped", "orphans",
    # quality.json "suspect" (prices) and warnings
    "suspect_prices", "suspended_stations", "pools_without_coordinates", "pools_with_closing_hours",
    "opening_hours_invalid", "connector_current_conflicts", "invalid_records", "texts_truncated",
)


def new_counters():
    counters = {key: 0 for key in COUNTER_KEYS}
    counters["no_connector_by_operator"] = {}  # operator id -> skipped points (warning in quality.json)
    return counters


# --------------------------------------------------------------------------
# input
# --------------------------------------------------------------------------

def load_json(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_eipa_dir(directory, resources=("dictionary", "operator", "pool", "station", "point", "dynamic")):
    """Read EIPA export files (`<resource>.json`) from a directory."""
    from importer.eipa_client import check_shape  # noqa: PLC0415 — avoid a cycle at import time

    files = {}
    for name in resources:
        path = os.path.join(directory, f"{name}.json")
        try:
            data = load_json(path)
        except FileNotFoundError:
            raise InputError(f"brak pliku {path}") from None
        except json.JSONDecodeError as exc:
            raise InputError(f"{path}: niepoprawny JSON ({exc})") from None
        problem = check_shape(name, data)
        if problem:
            raise InputError(f"{path}: {problem}")
        files[name] = data
    return files


class InputError(Exception):
    """Input files missing or malformed (the import stops, nothing is written)."""


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def utc_now_z():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def haversine_m(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_id(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _coords(lat, lon):
    if _is_number(lat) and _is_number(lon) and -90 <= lat <= 90 and -180 <= lon <= 180:
        return lat, lon
    return None


def location_suspect(lat, lon):
    return not (config.POLAND_LAT[0] <= lat <= config.POLAND_LAT[1]
                and config.POLAND_LON[0] <= lon <= config.POLAND_LON[1])


def text(value, limit, counters=None):
    """EIPA text -> stripped string (truncated to `limit`) or None."""
    if value is None:
        return None
    out = (value if isinstance(value, str) else str(value)).strip()
    if not out:
        return None
    if len(out) > limit:
        if counters is not None:
            counters["texts_truncated"] += 1
        out = out[: limit - 1] + "…"
    return out


def _hhmm(value, allow_24):
    match = _HHMM.match(value) if isinstance(value, str) else None
    if not match:
        return None
    hours, minutes = int(match.group(1)), int(match.group(2))
    if (0 <= hours <= 23 and 0 <= minutes <= 59) or (allow_24 and hours == 24 and minutes == 0):
        return f"{hours:02d}:{minutes:02d}"
    return None


def opening_hours(entries, counters):
    """EIPA operating_hours -> [{weekday, from, to}] (copied; invalid entries skipped)."""
    out = []
    for entry in entries if isinstance(entries, list) else []:
        weekday = entry.get("weekday") if isinstance(entry, dict) else None
        start = _hhmm(entry.get("from_time"), False) if isinstance(entry, dict) else None
        end = _hhmm(entry.get("to_time"), True) if isinstance(entry, dict) else None
        if not (isinstance(weekday, int) and not isinstance(weekday, bool) and 1 <= weekday <= 7) or not start or not end:
            counters["opening_hours_invalid"] += 1
            continue
        out.append({"weekday": weekday, "from": start, "to": end})
    return out


def address(pool):
    street = text(pool.get("street"), config.MAX_TEXT_LEN) or ""
    house = text(pool.get("house_number"), config.MAX_TEXT_LEN) or ""
    addition = text(pool.get("house_number_addition"), config.MAX_TEXT_LEN) or ""
    if addition:
        house = f"{house}{addition}" if addition.isalnum() and len(addition) <= 2 else f"{house} {addition}".strip()
    line = f"{street} {house}".strip()
    postal = text(pool.get("postal_code"), config.MAX_TEXT_LEN) or ""
    city = text(pool.get("city"), config.MAX_TEXT_LEN) or ""
    place = " ".join(part for part in (postal, city) if part)
    return text(", ".join(part for part in (line, place) if part), config.MAX_TEXT_LEN)


class NetworkMatcher:
    """data/networks.json (§4.4): operator ids first, then name patterns; cached."""

    def __init__(self, networks):
        self.networks = networks.get("networks", []) if isinstance(networks, dict) else []
        self.ids = [net["id"] for net in self.networks]
        self._by_operator = {}
        for net in self.networks:
            for op_id in net.get("eipa_operator_ids", []):
                self._by_operator.setdefault(op_id, net["id"])
        self._patterns = [(net["id"], adhoc.compile_pattern(p["pattern"], p.get("flags", "")))
                          for net in self.networks for p in net.get("eipa_operator_name_patterns", [])]
        self._cache = {}

    def match(self, operator_id, operator_name):
        key = (operator_id, operator_name)
        if key not in self._cache:
            found = self._by_operator.get(operator_id)
            if found is None:
                for net_id, regex in self._patterns:
                    if regex.search(operator_name or ""):
                        found = net_id
                        break
            self._cache[key] = found
        return self._cache[key]


# --------------------------------------------------------------------------
# stations.json (§4.2)
# --------------------------------------------------------------------------

def mode_currents(point, modes):
    """Currents named by the point's charging_solutions (dictionary charging_mode)."""
    out = set()
    for solution in point.get("charging_solutions") or []:
        name = modes.get(solution.get("mode")) if isinstance(solution, dict) else None
        if not name:
            continue
        if "DC" in name:
            out.add("DC")
        elif "AC" in name:
            out.add("AC")
    return out


def connector_current(interface, power, currents_from_modes):
    """(current, conflict) for one connector — see the module docstring."""
    if interface in DC_ONLY_INTERFACES:
        return "DC", bool(currents_from_modes) and "DC" not in currents_from_modes
    if interface in AC_ONLY_INTERFACES:
        return "AC", bool(currents_from_modes) and "AC" not in currents_from_modes
    if len(currents_from_modes) == 1:
        return next(iter(currents_from_modes)), False
    return ("DC" if _is_number(power) and power > config.AC_MAX_POWER_KW else "AC"), False


def point_out(point, modes, counters):
    """EIPA point -> §4.2 point, or None when it has no connector."""
    connectors = [c for c in point.get("connectors") or [] if isinstance(c, dict)]
    if not connectors:
        return None
    currents_from_modes = mode_currents(point, modes)
    out = []
    for conn in connectors:
        interfaces = conn.get("interfaces") or []
        interface = interfaces[0] if interfaces else None
        power = conn.get("power") if _is_number(conn.get("power")) and conn.get("power") >= 0 else None
        current, conflict = connector_current(interface, power, currents_from_modes)
        counters["connector_current_conflicts"] += conflict
        cable = conn.get("cable_attached")
        out.append({"type": INTERFACE_TYPE.get(interface, "Other"), "current": current, "power_kw": power,
                    "cable_attached": cable if isinstance(cable, bool) else None})
    currents = sorted({c["current"] for c in out})
    max_power = {cur: max((c["power_kw"] for c in out if c["current"] == cur and c["power_kw"] is not None), default=None)
                 for cur in currents}
    return {"id": point["id"], "currents": currents, "max_power_kw": max_power, "connectors": out}


def build_stations(files, matcher, counters):
    """EIPA static files -> stations.json FeatureCollection."""
    modes = {m.get("id"): m.get("name") or "" for m in files["dictionary"].get("charging_mode", []) if isinstance(m, dict)}
    operators = {o.get("id"): o for o in files["operator"]["data"] if isinstance(o, dict)}
    stations_by_pool = {}
    for station in files["station"]["data"]:
        if isinstance(station, dict) and _is_id(station.get("id")):
            stations_by_pool.setdefault(station.get("pool_id"), []).append(station)
        else:
            counters["invalid_records"] += 1
    points_by_station = {}
    for point in files["point"]["data"]:
        if isinstance(point, dict) and _is_id(point.get("id")):
            points_by_station.setdefault(point.get("station_id"), []).append(point)
        else:
            counters["invalid_records"] += 1

    features = []
    for pool in files["pool"]["data"]:
        if not isinstance(pool, dict) or not _is_id(pool.get("id")) or not _is_id(pool.get("operator_id")):
            counters["invalid_records"] += 1
            continue
        operator = operators.get(pool["operator_id"], {})
        network_id = matcher.match(pool["operator_id"], operator.get("name"))
        pool_coords = _coords(pool.get("latitude"), pool.get("longitude"))
        if pool.get("closing_hours"):
            counters["pools_with_closing_hours"] += 1
        groups = {"pool": []}
        electric = 0
        for station in stations_by_pool.get(pool["id"], []):
            if station.get("type") != "E":
                counters["non_electric_stations"] += 1
                continue
            if station.get("suspended") is True:
                counters["suspended_stations"] += 1
                continue
            electric += 1
            own = _coords(station.get("latitude"), station.get("longitude"))
            far = (pool_coords is not None and own is not None
                   and haversine_m(pool_coords[0], pool_coords[1], own[0], own[1]) > config.SEPARATE_STATION_M)
            groups.setdefault(("station", station["id"]) if far else "pool", []).append(station)
        if pool_coords is None and groups["pool"]:
            counters["pools_without_coordinates"] += 1
            groups["pool"] = []
        for key, stations in groups.items():
            points = []
            for station in stations:
                for point in points_by_station.get(station["id"], []):
                    out = point_out(point, modes, counters)
                    if out is None:
                        counters["points_without_electric_connector"] += 1
                        by_operator = counters["no_connector_by_operator"]
                        by_operator[pool["operator_id"]] = by_operator.get(pool["operator_id"], 0) + 1
                        continue
                    points.append(out)
            if not points:
                continue
            if key == "pool":
                feature_id, kind, (lat, lon) = pool["id"], "pool", pool_coords
            else:
                feature_id, kind = key[1], "station"
                lat, lon = _coords(stations[0].get("latitude"), stations[0].get("longitude"))
            location = stations[0].get("location") if isinstance(stations[0].get("location"), dict) else {}
            name = text(pool.get("name"), config.MAX_NAME_LEN, counters) or text(pool.get("code"), config.MAX_NAME_LEN) or ""
            features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]}, "properties": {
                "id": feature_id,
                "kind": kind,
                "pool_id": pool["id"],
                "station_ids": [s["id"] for s in stations],
                "name": name,
                "address": address(pool),
                "city": text(pool.get("city"), config.MAX_TEXT_LEN, counters),
                "province": text(location.get("province"), config.MAX_TEXT_LEN, counters),
                "operator_id": pool["operator_id"],
                "operator_name": text(pool.get("operator_name") or operator.get("name"), config.MAX_TEXT_LEN, counters),
                "network_id": network_id,
                "directions": text(pool.get("accessibility"), config.MAX_TEXT_LEN, counters),
                "opening_hours": opening_hours(pool.get("operating_hours"), counters),
                "closed_until": None,
                "suspect": location_suspect(lat, lon),
                "points": points,
            }})
    return {"type": "FeatureCollection", "features": features}


def point_contexts(stations):
    """point id -> context for prices (pool, operator, network, currents), in Feature order."""
    out = {}
    for feature in stations.get("features", []):
        props = feature["properties"]
        for point in props["points"]:
            out[point["id"]] = {"pool_id": props["pool_id"], "operator_id": props["operator_id"],
                                "network_id": props["network_id"], "currents": point["currents"]}
    return out


# --------------------------------------------------------------------------
# dynamic.json (§4.3)
# --------------------------------------------------------------------------

class Interpretation:
    """data/adhoc_interpretation.json with compiled literal rules."""

    def __init__(self, data):
        self.data = data
        self.literal_rules = data.get("literal_rules", [])
        self.compiled = {r["id"]: adhoc.compile_pattern(r["pattern"], r.get("flags", "")) for r in self.literal_rules}
        self.effects = {r["id"]: r.get("effect") or {} for r in self.literal_rules}
        self._settings = {}

    def current_price_settings(self, network_id, operator_id):
        key = (network_id, operator_id)
        if key not in self._settings:
            self._settings[key] = adhoc.current_price_settings(self.data, network_id, operator_id)
        return self._settings[key]


def _parse_price(value):
    """EIPA price string -> non-negative finite float, else None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = adhoc.parse_number(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number >= 0 else None


def adhoc_out(prices, interp, ctx, now, counters):
    """EIPA prices[] of one point -> §4.3 `adhoc` (current price only)."""
    usable = []
    for entry in prices if isinstance(prices, list) else []:
        if not isinstance(entry, dict) or _parse_price(entry.get("price")) is None:
            counters["prices_null"] += 1
        elif entry.get("unit") not in PRICE_UNITS:
            counters["prices_other_unit"] += 1
        else:
            usable.append(entry)
    network_id, operator_id = ctx["network_id"], ctx["operator_id"]
    mode, window = interp.current_price_settings(network_id, operator_id)
    current = adhoc.select_current_prices(usable, mode, window)
    counters["prices_history_dropped"] += len(usable) - len(current)
    out = []
    for entry in current:
        value = _parse_price(entry["price"])
        unit = entry.get("unit")
        literal = adhoc.normalize_literal(entry.get("literal"))
        rule_id, params = adhoc.match_literal(interp.literal_rules, literal, unit, network_id, operator_id, interp.compiled)
        suspect = (now - adhoc.parse_eipa_ts(entry["ts"])).days > config.MAX_PRICE_AGE_DAYS
        if interp.effects.get(rule_id, {}).get("type") not in NON_RANGE_EFFECTS and unit in ("kWh", "min"):
            low, high = config.KWH_PRICE_RANGE if unit == "kWh" else config.MIN_PRICE_RANGE
            if not low <= value <= high:
                suspect = True
        item = {"price": value, "unit": unit, "literal": text(literal, config.MAX_LITERAL_LEN, counters),
                "ts": adhoc.to_utc_z(entry["ts"]), "suspect": suspect}
        if rule_id is not None:
            item["lit_rule"] = rule_id
            item["params"] = params
        out.append(item)
        counters["suspect_prices"] += suspect
    return out


def _status(record):
    status = record.get("status") if isinstance(record, dict) else None
    if not isinstance(status, dict) or status.get("status") not in (0, 1) or isinstance(status.get("status"), bool):
        return None, None, None
    availability = status.get("availability")
    if availability not in (0, 1) or isinstance(availability, bool):
        availability = None
    try:
        ts = adhoc.to_utc_z(status.get("ts"))
    except (TypeError, ValueError):
        ts = None
    return availability, status["status"], ts


def eipa_now(dynamic_doc, fallback_utc):
    """Reference time for price age: `generated` of the EIPA dynamic file."""
    try:
        return adhoc.parse_eipa_ts(dynamic_doc.get("generated"))
    except (TypeError, ValueError, AttributeError):
        return adhoc.parse_eipa_ts(fallback_utc)


def build_dynamic(dynamic_doc, contexts, interp, now, counters, known_point_ids=None):
    """EIPA dynamic file -> dynamic.json for the points in `contexts` (Feature order).

    `known_point_ids`: all point ids of the EIPA point file (orphans = dynamic
    records of unknown points); None = count records of points not on the map.
    """
    by_point = {}
    for record in dynamic_doc["data"]:
        if not isinstance(record, dict):
            counters["invalid_records"] += 1
            continue
        pid = record.get("point_id")
        known = known_point_ids if known_point_ids is not None else contexts
        if pid not in known:
            counters["orphans"] += 1
            continue
        by_point.setdefault(pid, record)
    points = {}
    for pid, ctx in contexts.items():
        record = by_point.get(pid, {})
        availability, status, status_ts = _status(record)
        points[str(pid)] = {
            "availability": availability,
            "status": status,
            "status_ts": status_ts,
            "adhoc": adhoc_out(record.get("prices") or [], interp, ctx, now, counters),
        }
    return {"points": points}


# --------------------------------------------------------------------------
# network_stats.json (PLAN §5, D-018)
# --------------------------------------------------------------------------

def _scope_rank(rule, ctx):
    if not adhoc.scope_matches(rule, ctx["network_id"], ctx["operator_id"]):
        return None
    return 4 * (rule.get("operator_ids") is not None) + 2 * (rule.get("network_id", "*") != "*")


def variant_strategy(interp_data, ctx):
    best, best_rank = None, -1
    for item in interp_data.get("kwh_variants", []):
        rank = _scope_rank(item, ctx)
        if rank is not None and rank > best_rank:
            best, best_rank = item, rank
    return best["strategy"] if best else "range"


def eipa_energy_price(entries, current, ctx, interp):
    """(per_kwh or None, suspect) of the EIPA ad hoc energy price for one current.

    The energy part of the pricing semantics (fixtures/pricing-cases.json
    conventions, tools/pricing_reference.resolve_eipa_adhoc): literal rule
    effects, `kwh_variants`; a range (several prices) gives None.
    """
    energy, extras = [], []
    for entry in entries:
        effect = interp.effects.get(entry.get("lit_rule")) if entry.get("lit_rule") is not None else None
        etype = (effect or {}).get("type")
        ecur = (effect or {}).get("current")
        if etype == "ignore":
            continue
        if etype in ("session_fee", "min_session_cost"):
            extras.append({"current": ecur, "suspect": entry["suspect"]})
            continue
        if entry.get("unit") == "kWh":
            energy.append({"price": entry["price"], "current": ecur, "suspect": entry["suspect"]})
    if variant_strategy(interp.data, ctx) == "lower_ac_higher_dc":
        if {"AC", "DC"} <= set(ctx.get("currents") or []) and len(energy) == 2 \
                and all(c["current"] is None for c in energy):
            low, high = sorted(energy, key=lambda c: c["price"])
            if low["price"] != high["price"]:
                low["current"], high["current"] = "AC", "DC"
    mine = [c for c in energy if c["current"] in (None, current)]
    prices = sorted({c["price"] for c in mine})
    suspect = any(c["suspect"] for c in mine) or any(e["suspect"] for e in extras if e["current"] in (None, current))
    return (prices[0] if len(prices) == 1 else None), suspect


def build_network_stats(stations, dynamic, matcher, interp, generated_at):
    buckets = {net_id: {cur: {"samples": [], "total": 0} for cur in ("AC", "DC")} for net_id in matcher.ids}
    for feature in stations["features"]:
        props = feature["properties"]
        net_id = props["network_id"]
        if net_id not in buckets:
            continue
        for point in props["points"]:
            ctx = {"pool_id": props["pool_id"], "network_id": net_id, "operator_id": props["operator_id"],
                   "currents": point["currents"]}
            entries = dynamic["points"].get(str(point["id"]), {}).get("adhoc", [])
            for cur in point["currents"]:
                bucket = buckets[net_id][cur]
                bucket["total"] += 1
                per_kwh, suspect = eipa_energy_price(entries, cur, ctx, interp)
                if per_kwh is not None and not suspect:
                    bucket["samples"].append(per_kwh)
    return {"generated_at": generated_at, "networks": {
        net_id: {cur: {"median_per_kwh": statistics.median(b["samples"]) if b["samples"] else None,
                       "n_points": len(b["samples"]), "n_points_total": b["total"]} for cur, b in curs.items()}
        for net_id, curs in buckets.items()}}


# --------------------------------------------------------------------------
# meta.json
# --------------------------------------------------------------------------

def build_meta(stations_generated_at, dynamic_generated_at, eipa_generated):
    def ts(value):
        return value if isinstance(value, str) and _EIPA_TS.match(value) else None
    return {"stations_generated_at": stations_generated_at, "dynamic_generated_at": dynamic_generated_at,
            "source": SOURCE,
            "eipa_generated": {name: ts(eipa_generated.get(name)) for name in ("operator", "pool", "station", "point", "dynamic")}}


_EIPA_TS = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(Z|[+-]\d{2}:\d{2})$")

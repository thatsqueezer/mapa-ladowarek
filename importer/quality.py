"""Import quality: blocking checks, `suspect` flags summary, quality.json (PLAN §6 WP2).

Blocking checks (publication is refused unless --force-publish):

* `schema_invariant` — the outputs break a key invariant of the contracts
  (required fields, types, ranges, references). Checked here with the
  standard library (`check_invariants`); the full JSON Schema validation
  (`tools/check_schemas.py`, jsonschema) is a separate step of the publish
  workflow (WP6), see docs/DECISIONS.md;
* `no_features` — nothing to put on the map;
* `features_drop` — the number of locations (Features) dropped by more than
  QUALITY_MAX_DROP_PCT % compared with --previous-dir (no previous data:
  warning `no_previous`, no block);
* `status_share_drop` — the share of points with a status dropped by more
  than QUALITY_MAX_STATUS_DROP_PP percentage points.

`suspect` flags (no block) are set by importer/transform.py: locations outside
Poland or with swapped coordinates, kWh price outside 0.5–6 PLN, per-minute
price outside 0–3 PLN, price `ts` older than 365 days.

Standard library only.
"""

import math
import re

from importer import config

NO_PREVIOUS_MESSAGE = "Brak poprzedniej publikacji (--previous-dir) — porównanie liczby lokalizacji pominięte."

_UTC = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_HHMM_END = re.compile(r"^(([01]\d|2[0-3]):[0-5]\d|24:00)$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
_POINT_KEY = re.compile(r"^[1-9]\d*$")

CONNECTOR_TYPES = ("CCS2", "CCS1", "CHAdeMO", "Type2", "Type1", "Tesla", "Domestic", "IEC309", "MCS", "Other")
FEATURE_KEYS = ("id", "kind", "pool_id", "station_ids", "name", "address", "city", "province", "operator_id",
                "operator_name", "network_id", "directions", "opening_hours", "closed_until", "suspect", "points")
PRICE_KEYS = {"price", "unit", "literal", "ts", "suspect", "lit_rule", "params"}
PARAM_KEYS = {"per_min", "from_min", "to_min", "cap_pln", "amount"}


def pct(part, whole):
    return round(100 * part / whole, 2) if whole else None


# --------------------------------------------------------------------------
# runtime invariants (stdlib subset of schemas/*.schema.json)
# --------------------------------------------------------------------------

def _int(value, minimum=None):
    ok = isinstance(value, int) and not isinstance(value, bool)
    return ok and (minimum is None or value >= minimum)


def _num(value, minimum=None):
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return ok and (minimum is None or value >= minimum)


def _opt_text(value, limit):
    return value is None or (isinstance(value, str) and len(value) <= limit)


class _Errors(list):
    LIMIT = 50

    def add(self, where, message):
        if len(self) < self.LIMIT:
            self.append(f"{where}: {message}")
        elif len(self) == self.LIMIT:
            self.append("… (kolejne błędy pominięte)")


def _check_stations(errors, stations, network_ids):
    if not isinstance(stations, dict) or stations.get("type") != "FeatureCollection" \
            or not isinstance(stations.get("features"), list) or set(stations) != {"type", "features"}:
        errors.add("stations.json", "oczekiwano FeatureCollection z listą features")
        return set()
    seen, point_ids = set(), set()
    for index, feature in enumerate(stations["features"]):
        where = f"stations.json features[{index}]"
        geometry = feature.get("geometry") if isinstance(feature, dict) else None
        props = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(geometry, dict) or geometry.get("type") != "Point":
            errors.add(where, "geometry musi być Point")
            continue
        coords = geometry.get("coordinates")
        if not (isinstance(coords, list) and len(coords) == 2 and _num(coords[0]) and _num(coords[1])
                and -180 <= coords[0] <= 180 and -90 <= coords[1] <= 90):
            errors.add(where, f"niepoprawne współrzędne {coords!r}")
        if not isinstance(props, dict) or set(props) != set(FEATURE_KEYS):
            errors.add(where, "properties: brakujące lub nadmiarowe pola")
            continue
        where = f"{where} (id={props.get('id')})"
        if props["kind"] not in ("pool", "station") or not _int(props["id"], 1) or not _int(props["pool_id"], 1):
            errors.add(where, "kind/id/pool_id")
        elif props["kind"] == "pool" and props["id"] != props["pool_id"]:
            errors.add(where, "dla kind=pool id musi być równe pool_id")
        key = (props["kind"], props["id"])
        if key in seen:
            errors.add(where, f"zduplikowana Feature {key}")
        seen.add(key)
        sids = props["station_ids"]
        if not (isinstance(sids, list) and sids and all(_int(s, 1) for s in sids) and len(set(sids)) == len(sids)) \
                or (props["kind"] == "station" and len(sids) != 1):
            errors.add(where, "station_ids")
        if not (isinstance(props["name"], str) and len(props["name"]) <= config.MAX_NAME_LEN):
            errors.add(where, "name")
        for field in ("address", "city", "province", "operator_name", "directions"):
            if not _opt_text(props[field], config.MAX_TEXT_LEN):
                errors.add(where, field)
        if not _int(props["operator_id"], 1):
            errors.add(where, "operator_id")
        net = props["network_id"]
        if net is not None and (not isinstance(net, str) or not _SLUG.match(net) or (network_ids is not None and net not in network_ids)):
            errors.add(where, f"network_id {net!r}")
        hours = props["opening_hours"]
        if not isinstance(hours, list) or any(
                not isinstance(h, dict) or set(h) != {"weekday", "from", "to"} or not _int(h["weekday"], 1) or h["weekday"] > 7
                or not isinstance(h["from"], str) or not _HHMM.match(h["from"])
                or not isinstance(h["to"], str) or not _HHMM_END.match(h["to"]) for h in hours):
            errors.add(where, "opening_hours")
        if props["closed_until"] is not None and not (isinstance(props["closed_until"], str) and _UTC.match(props["closed_until"])):
            errors.add(where, "closed_until")
        if not isinstance(props["suspect"], bool):
            errors.add(where, "suspect")
        points = props["points"]
        if not isinstance(points, list) or not points:
            errors.add(where, "points: pusta lista")
            continue
        for point in points:
            _check_point(errors, where, point, point_ids)
    return point_ids


def _check_point(errors, where, point, point_ids):
    if not isinstance(point, dict) or set(point) != {"id", "currents", "max_power_kw", "connectors"} or not _int(point["id"], 1):
        errors.add(where, "punkt: pola id/currents/max_power_kw/connectors")
        return
    here = f"{where} punkt {point['id']}"
    if point["id"] in point_ids:
        errors.add(here, "punkt występuje w więcej niż jednej Feature")
    point_ids.add(point["id"])
    connectors = point["connectors"]
    if not isinstance(connectors, list) or not connectors:
        errors.add(here, "connectors: pusta lista")
        return
    for conn in connectors:
        if not isinstance(conn, dict) or set(conn) != {"type", "current", "power_kw", "cable_attached"} \
                or conn["type"] not in CONNECTOR_TYPES or conn["current"] not in ("AC", "DC") \
                or not (conn["power_kw"] is None or _num(conn["power_kw"], 0)) \
                or not (conn["cable_attached"] is None or isinstance(conn["cable_attached"], bool)):
            errors.add(here, f"niepoprawne złącze {conn!r}")
            return
    currents = sorted({c["current"] for c in connectors})
    if point["currents"] != currents:
        errors.add(here, f"currents {point['currents']} ≠ prądy złączy {currents}")
    max_power = point["max_power_kw"]
    if not isinstance(max_power, dict) or sorted(max_power) != currents:
        errors.add(here, "max_power_kw: klucze ≠ prądy złączy")
        return
    for cur in currents:
        powers = [c["power_kw"] for c in connectors if c["current"] == cur and c["power_kw"] is not None]
        if max_power[cur] != (max(powers) if powers else None):
            errors.add(here, f"max_power_kw.{cur}")


def _check_dynamic(errors, dynamic, point_ids, literal_rule_ids):
    if not isinstance(dynamic, dict) or set(dynamic) != {"points"} or not isinstance(dynamic["points"], dict):
        errors.add("dynamic.json", "oczekiwano {\"points\": {...}}")
        return
    for key, value in dynamic["points"].items():
        where = f"dynamic.json points[{key}]"
        if not _POINT_KEY.match(key) or int(key) not in point_ids:
            errors.add(where, "punkt nie występuje w stations.json")
        if not isinstance(value, dict) or set(value) != {"availability", "status", "status_ts", "adhoc"}:
            errors.add(where, "pola availability/status/status_ts/adhoc")
            continue
        if value["status"] not in (0, 1, None) or value["availability"] not in (0, 1, None) \
                or isinstance(value["status"], bool) or isinstance(value["availability"], bool):
            errors.add(where, "status/availability ∉ {0, 1, null}")
        if value["status"] is None and (value["availability"] is not None or value["status_ts"] is not None):
            errors.add(where, "status null, a availability/status_ts nie")
        if value["status_ts"] is not None and not (isinstance(value["status_ts"], str) and _UTC.match(value["status_ts"])):
            errors.add(where, "status_ts")
        if not isinstance(value["adhoc"], list):
            errors.add(where, "adhoc musi być listą")
            continue
        for index, entry in enumerate(value["adhoc"]):
            _check_price(errors, f"{where} adhoc[{index}]", entry, literal_rule_ids)
    missing = [pid for pid in point_ids if str(pid) not in dynamic["points"]]
    if missing:
        errors.add("dynamic.json", f"brak wpisów dla {len(missing)} punktów ze stations.json (np. {sorted(missing)[:5]})")


def _check_price(errors, where, entry, literal_rule_ids):
    if not isinstance(entry, dict) or not {"price", "unit", "literal", "ts", "suspect"} <= set(entry) <= PRICE_KEYS:
        errors.add(where, "pola ceny")
        return
    if not _num(entry["price"], 0):
        errors.add(where, f"price {entry['price']!r} nie jest liczbą ≥ 0")
    if entry["unit"] not in ("kWh", "min", None):
        errors.add(where, f"unit {entry['unit']!r}")
    literal = entry["literal"]
    if literal is not None and not (isinstance(literal, str) and 1 <= len(literal) <= config.MAX_LITERAL_LEN):
        errors.add(where, "literal")
    if not (isinstance(entry["ts"], str) and _UTC.match(entry["ts"])):
        errors.add(where, "ts")
    if not isinstance(entry["suspect"], bool):
        errors.add(where, "suspect")
    if "params" in entry and "lit_rule" not in entry:
        errors.add(where, "params bez lit_rule")
    if "lit_rule" in entry:
        rule = entry["lit_rule"]
        if not isinstance(rule, str) or not _SLUG.match(rule) or (literal_rule_ids is not None and rule not in literal_rule_ids):
            errors.add(where, f"lit_rule {rule!r}")
    params = entry.get("params", {})
    if not isinstance(params, dict) or not set(params) <= PARAM_KEYS or not all(_num(v, 0) for v in params.values()):
        errors.add(where, f"params {params!r}")


def _check_network_stats(errors, stats, network_ids):
    if not isinstance(stats, dict) or set(stats) != {"generated_at", "networks"} or not isinstance(stats["networks"], dict):
        errors.add("network_stats.json", "pola generated_at/networks")
        return
    for net, curs in stats["networks"].items():
        if network_ids is not None and net not in network_ids:
            errors.add("network_stats.json", f"nieznana sieć {net!r}")
        if not isinstance(curs, dict) or set(curs) != {"AC", "DC"}:
            errors.add(f"network_stats.json {net}", "klucze AC/DC")
            continue
        for cur, stat in curs.items():
            ok = (isinstance(stat, dict) and set(stat) == {"median_per_kwh", "n_points", "n_points_total"}
                  and _int(stat["n_points"], 0) and _int(stat["n_points_total"], 0)
                  and stat["n_points"] <= stat["n_points_total"]
                  and ((stat["n_points"] == 0 and stat["median_per_kwh"] is None)
                       or (stat["n_points"] > 0 and _num(stat["median_per_kwh"], 0))))
            if not ok:
                errors.add(f"network_stats.json {net}.{cur}", f"niepoprawne {stat!r}")


def _check_meta(errors, meta):
    keys = {"stations_generated_at", "dynamic_generated_at", "source", "eipa_generated"}
    if not isinstance(meta, dict) or set(meta) != keys:
        errors.add("meta.json", "pola")
        return
    for key in ("stations_generated_at", "dynamic_generated_at"):
        if not (isinstance(meta[key], str) and _UTC.match(meta[key])):
            errors.add("meta.json", key)
    if meta["source"] != "EIPA (UDT)":
        errors.add("meta.json", "source")
    if not isinstance(meta["eipa_generated"], dict) or set(meta["eipa_generated"]) != {"operator", "pool", "station", "point", "dynamic"}:
        errors.add("meta.json", "eipa_generated")


def check_invariants(outputs, network_ids=None, literal_rule_ids=None):
    """Key contract invariants of stations/dynamic/meta/network_stats (stdlib only).

    Returns a list of readable messages (empty = OK). Not a full JSON Schema
    validation — that is tools/check_schemas.py in CI and in the publish workflow.
    """
    errors = _Errors()
    point_ids = _check_stations(errors, outputs.get("stations"), network_ids)
    _check_dynamic(errors, outputs.get("dynamic"), point_ids, literal_rule_ids)
    _check_network_stats(errors, outputs.get("network_stats"), network_ids)
    _check_meta(errors, outputs.get("meta"))
    return list(errors)


# --------------------------------------------------------------------------
# previous publication
# --------------------------------------------------------------------------

def status_share_pct(dynamic):
    points = dynamic.get("points", {}) if isinstance(dynamic, dict) else {}
    with_status = sum(1 for v in points.values() if isinstance(v, dict) and v.get("status") is not None)
    return pct(with_status, len(points))


def previous_summary(prev_stations, prev_dynamic):
    """{features, points_with_status_pct} of the previous publication or None."""
    if not isinstance(prev_stations, dict) or not isinstance(prev_stations.get("features"), list):
        return None
    return {"features": len(prev_stations["features"]),
            "points_with_status_pct": status_share_pct(prev_dynamic) if prev_dynamic is not None else None}


# --------------------------------------------------------------------------
# quality.json
# --------------------------------------------------------------------------

def build_report(outputs, counters, generated_at, operator_names, previous=None, force_publish=False,
                 network_ids=None, literal_rule_ids=None, extra_warnings=()):
    """Return the quality.json document (`ok` = no blockers)."""
    stations, dynamic = outputs["stations"], outputs["dynamic"]
    features = [f["properties"] for f in stations["features"]]
    dyn_points = dynamic["points"]
    n_points = len(dyn_points)
    with_price = sum(1 for v in dyn_points.values() if any(e["unit"] == "kWh" for e in v["adhoc"]))
    with_status = sum(1 for v in dyn_points.values() if v["status"] is not None)
    op_points, op_mapped = {}, set()
    for props in features:
        op_points[props["operator_id"]] = op_points.get(props["operator_id"], 0) + len(props["points"])
        if props["network_id"] is not None:
            op_mapped.add(props["operator_id"])
    mapped_points = sum(len(p["points"]) for p in features if p["network_id"] is not None)
    operators = sorted(op_points)
    unmapped = sorted((o for o in operators if o not in op_mapped), key=lambda o: (-op_points[o], o))

    blockers, warnings = [], []
    for message in check_invariants(outputs, network_ids, literal_rule_ids):
        blockers.append({"code": "schema_invariant", "message": f"Niezgodność z kontraktem: {message}"})
    if not features:
        blockers.append({"code": "no_features", "message": "Import nie dał żadnej lokalizacji na mapie."})

    status_pct = pct(with_status, n_points)
    prev_block = None
    if previous is None:
        warnings.append({"code": "no_previous", "message": NO_PREVIOUS_MESSAGE})
    else:
        prev_features = previous["features"]
        drop = round(100 * (prev_features - len(features)) / prev_features, 2) if prev_features else 0.0
        prev_status = previous.get("points_with_status_pct")
        status_drop = round(prev_status - (status_pct or 0), 2) if prev_status is not None else 0.0
        prev_block = {"features": prev_features, "points_with_status_pct": prev_status,
                      "features_drop_pct": drop, "status_share_drop_pp": status_drop}
        if drop > config.QUALITY_MAX_DROP_PCT:
            blockers.append({"code": "features_drop", "message":
                             f"Liczba lokalizacji spadła o {drop}% ({prev_features} → {len(features)}); "
                             f"próg {config.QUALITY_MAX_DROP_PCT:g}%."})
        if status_drop > config.QUALITY_MAX_STATUS_DROP_PP:
            blockers.append({"code": "status_share_drop", "message":
                             f"Udział punktów ze statusem spadł o {status_drop} pp ({prev_status}% → {status_pct}%); "
                             f"próg {config.QUALITY_MAX_STATUS_DROP_PP:g} pp."})
        if prev_status is None:
            warnings.append({"code": "no_previous_status", "message":
                             "Brak poprzedniego dynamic.json — porównanie udziału statusów pominięte."})

    warnings.extend(_counter_warnings(counters, operator_names))
    warnings.extend(extra_warnings)
    if force_publish and blockers:
        warnings.append({"code": "force_publish", "message":
                         "Publikacja wymuszona (force_publish) mimo blokad jakości."})

    return {
        "generated_at": generated_at,
        "ok": not blockers,
        "force_publish": bool(force_publish),
        "counts": {"features": len(features), "pools": len({p["pool_id"] for p in features}),
                   "stations": sum(len(p["station_ids"]) for p in features), "points": n_points,
                   "points_with_adhoc_price": with_price, "points_with_status": with_status,
                   "operators": len(operators), "operators_mapped": len(op_mapped)},
        "filtered": {key: counters[key] for key in ("non_electric_stations", "points_without_electric_connector",
                                                     "prices_null", "prices_other_unit", "prices_history_dropped",
                                                     "orphans")},
        "suspect": {"locations": sum(1 for p in features if p["suspect"]), "prices": counters["suspect_prices"]},
        "shares_pct": {"points_with_adhoc_price": pct(with_price, n_points), "points_with_status": status_pct,
                       "points_mapped": pct(mapped_points, n_points),
                       "operators_mapped": pct(len(op_mapped), len(operators))},
        "previous": prev_block,
        "blockers": blockers,
        "warnings": warnings,
        "unmapped_operators_top": [{"operator_id": o, "name": operator_names.get(o), "points": op_points[o]}
                                   for o in unmapped[:config.UNMAPPED_TOP_N]],
    }


COUNTER_WARNINGS = (
    ("suspended_stations", "suspended_stations",
     "Stacje zawieszone w EIPA (station.suspended = true) pominięte na mapie: {n}."),
    ("pools_with_closing_hours", "closing_hours_present",
     "Bazy z niepustym closing_hours: {n} — format nieznany, closed_until = null; sprawdź format i uzupełnij importer."),
    ("connector_current_conflicts", "connector_current_conflict",
     "Złącza o typie sprzecznym z charging_solutions punktu (prąd ustalony z typu złącza): {n}."),
    ("pools_without_coordinates", "pools_without_coordinates",
     "Bazy bez poprawnych współrzędnych pominięte: {n}."),
    ("opening_hours_invalid", "opening_hours_invalid",
     "Niepoprawne wpisy operating_hours pominięte: {n}."),
    ("invalid_records", "invalid_records",
     "Rekordy EIPA bez poprawnego id pominięte: {n}."),
    ("texts_truncated", "texts_truncated",
     "Zbyt długie teksty z EIPA skrócone do limitów kontraktu: {n}."),
)


def _counter_warnings(counters, operator_names):
    out = [{"code": code, "message": message.format(n=counters[key])}
           for key, code, message in COUNTER_WARNINGS if counters.get(key)]
    by_operator = counters.get("no_connector_by_operator") or {}
    if by_operator:
        top = sorted(by_operator.items(), key=lambda item: (-item[1], item[0]))[:5]
        names = ", ".join(f"{operator_names.get(op_id) or op_id} ({op_id}): {n}" for op_id, n in top)
        out.append({"code": "points_without_connectors", "message":
                    f"Punkty stacji elektrycznych bez złączy pominięte na mapie: {sum(by_operator.values())}; "
                    f"najwięcej: {names}."})
    return out

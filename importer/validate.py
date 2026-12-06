"""Validation of manually maintained data beyond JSON Schema (docs/PLAN.md §6 WP1).

Checks for `data/`:

* networks.json — unique ids, operator id assigned to two networks, name
  patterns (compile, flags, two networks matching one operator when an EIPA
  `operator.json` is given with --operators), own_operator_ids ⊆ eipa_operator_ids;
* adhoc_interpretation.json (§4.5, version 2) — unique ids, network
  references, literal rule patterns (flags kept separately, allowed named
  groups, examples / counter-examples actually (not) matching), effects that
  need captured values, specificity conflicts of `rules`, `kwh_variants`
  and `current_price.overrides`, time windows;
* tariffs.json (§4.6) — unique tariff / rule ids, `networks` and
  `base_tariff` references, `percent_of_tariff` cycles, rule specificity
  conflicts (weights 16/8/4/2/1), valid_from <= valid_to, currency PLN,
  prices_include_vat true, schedule null, adhoc_override restrictions.

Optional: --site-data DIR checks consistency of importer outputs
(stations.json, dynamic.json, network_stats.json) with each other and with
`data/`; --pricing-cases FILE validates the data embedded in
fixtures/pricing-cases.json.

JSON Schema validation is separate (tools/check_schemas.py, CI/tests only:
jsonschema is not a runtime dependency). This module uses the standard
library only and must not crash on schema-invalid input.

CLI: python3 -m importer.validate data/ [--site-data DIR] [--operators FILE]...
Exit code 0 = no errors (warnings allowed), 1 = errors, 2 = usage / I/O error.
"""

import argparse
import datetime as dt
import json
import os
import sys

from importer import adhoc

EXAMPLE_MARK = "PRZYKŁAD"
CONNECTOR_TYPES = ("CCS2", "CCS1", "CHAdeMO", "Type2", "Type1", "Tesla", "Domestic", "IEC309", "MCS", "Other")
ENERGY_TYPES = ("fixed_per_kwh", "same_as_adhoc", "percent_of_adhoc", "adhoc_plus", "percent_of_tariff")
RESERVED_TARIFF_IDS = ("adhoc",)


class Report:
    """Collects errors and warnings with readable locations."""

    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, where, message):
        self.errors.append(f"{where}: {message}")

    def warn(self, where, message):
        self.warnings.append(f"{where}: {message}")

    @property
    def ok(self):
        return not self.errors


def _label(kind, index, item):
    ident = item.get("id") if isinstance(item, dict) else None
    return f"{kind}[{index}]" + (f" (id={ident})" if ident is not None else "")


def _items(report, where, container, key):
    """Return container[key] if it is a list of objects, else report and []."""
    if not isinstance(container, dict):
        report.error(where, "oczekiwano obiektu JSON")
        return []
    value = container.get(key)
    if not isinstance(value, list):
        report.error(where, f"brak listy \"{key}\"")
        return []
    good = []
    for index, item in enumerate(value):
        if isinstance(item, dict):
            good.append((index, item))
        else:
            report.error(f"{where} {key}[{index}]", "oczekiwano obiektu")
    return good


def _parse_date(value):
    try:
        return dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def _parse_hhmm(value, allow_24=False):
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        return None
    try:
        hours, minutes = int(value[:2]), int(value[3:])
    except ValueError:
        return None
    if allow_24 and hours == 24 and minutes == 0:
        return 24 * 60
    if 0 <= hours <= 23 and 0 <= minutes <= 59:
        return hours * 60 + minutes
    return None


def _check_windows(report, where, windows):
    if windows is None:
        return
    if not isinstance(windows, list):
        report.error(where, "free_windows musi być listą")
        return
    for index, window in enumerate(windows):
        here = f"{where} free_windows[{index}]"
        if not isinstance(window, dict):
            report.error(here, "oczekiwano obiektu {from, to}")
            continue
        start = _parse_hhmm(window.get("from"))
        end = _parse_hhmm(window.get("to"), allow_24=True)
        if start is None or end is None:
            report.error(here, "godziny w formacie HH:MM (\"to\" może być \"24:00\")")
        elif start == end % (24 * 60):
            report.error(here, f"okno o zerowej długości ({window.get('from')}–{window.get('to')})")


def _check_example_mark(report, file_label, entries):
    marked = [str(item.get("id")) for _, item in entries if item.get("verified_by") == EXAMPLE_MARK]
    if marked:
        report.warn(file_label, f"{len(marked)} wpis(y) oznaczone verified_by = \"{EXAMPLE_MARK}\" "
                                f"(dane przykładowe, nie publikować jako prawdziwych): {', '.join(marked)}")
    return marked


# --------------------------------------------------------------------------
# networks.json
# --------------------------------------------------------------------------

def check_networks(report, data, operators=None, file_label="networks.json"):
    """Return the set of network ids (for references from other files)."""
    entries = _items(report, file_label, data, "networks")
    ids = {}
    operator_owner = {}
    patterns = []  # (network_id, compiled, raw)
    for index, net in entries:
        where = f"{file_label} {_label('networks', index, net)}"
        net_id = net.get("id")
        if not isinstance(net_id, str) or not net_id:
            report.error(where, "brak id sieci")
            continue
        if net_id in ids:
            report.error(where, f"zduplikowane id sieci \"{net_id}\" (pierwsze: networks[{ids[net_id]}])")
        else:
            ids[net_id] = index
        op_ids = net.get("eipa_operator_ids") or []
        for op_id in op_ids:
            if op_id in operator_owner and operator_owner[op_id] != net_id:
                report.error(where, f"operator EIPA {op_id} jest już przypisany do sieci \"{operator_owner[op_id]}\" "
                                    "— jeden operator może należeć tylko do jednej sieci")
            operator_owner.setdefault(op_id, net_id)
        own = net.get("own_operator_ids") or []
        missing = [op for op in own if op not in op_ids]
        if missing:
            report.error(where, f"own_operator_ids {missing} nie występują w eipa_operator_ids tej sieci")
        for p_index, pat in enumerate(net.get("eipa_operator_name_patterns") or []):
            here = f"{where} eipa_operator_name_patterns[{p_index}]"
            if not isinstance(pat, dict) or not isinstance(pat.get("pattern"), str):
                report.error(here, "oczekiwano {\"pattern\": \"…\", \"flags\": \"…\"}")
                continue
            try:
                compiled = adhoc.compile_pattern(pat["pattern"], pat.get("flags", ""))
            except ValueError as exc:
                report.error(here, f"wzorzec {pat['pattern']!r}: {exc}")
                continue
            for other_id, _, raw in patterns:
                if raw == (pat["pattern"], pat.get("flags", "")) and other_id != net_id:
                    report.error(here, f"ten sam wzorzec ma już sieć \"{other_id}\"")
            patterns.append((net_id, compiled, (pat["pattern"], pat.get("flags", ""))))

    if operators:
        for op in operators:
            if not isinstance(op, dict) or op.get("id") in operator_owner:
                continue  # ids are matched first, patterns do not apply
            name = op.get("name") or ""
            hits = sorted({net_id for net_id, compiled, _ in patterns if compiled.search(name)})
            if len(hits) > 1:
                report.error(file_label, f"operator EIPA {op.get('id')} \"{name}\" pasuje do wzorców kilku sieci: "
                                         f"{', '.join(hits)} — dopisz jego id do eipa_operator_ids właściwej sieci "
                                         "albo zawęź wzorce")
    _check_example_mark(report, file_label, entries)
    return set(ids)


def match_operator(networks_data, operator_id, operator_name):
    """Network id for an EIPA operator (ids first, then name patterns)."""
    nets = networks_data.get("networks", [])
    for net in nets:
        if operator_id in net.get("eipa_operator_ids", []):
            return net["id"]
    for net in nets:
        for pat in net.get("eipa_operator_name_patterns", []):
            if adhoc.compile_pattern(pat["pattern"], pat.get("flags", "")).search(operator_name or ""):
                return net["id"]
    return None


# --------------------------------------------------------------------------
# adhoc_interpretation.json
# --------------------------------------------------------------------------

def _scope_dims(rule):
    return (rule.get("operator_ids") is not None, rule.get("network_id", "*") != "*")


def _scopes_overlap(a, b):
    if a.get("network_id", "*") != b.get("network_id", "*"):
        return False
    ops_a, ops_b = a.get("operator_ids"), b.get("operator_ids")
    if ops_a is not None and ops_b is not None and not set(ops_a) & set(ops_b):
        return False
    return True


def _check_scope_ref(report, where, rule, network_ids):
    ref = rule.get("network_id", "*")
    if ref != "*" and network_ids is not None and ref not in network_ids:
        report.error(where, f"network_id \"{ref}\" nie istnieje w networks.json")


def _check_unique(report, where, entries, kind):
    seen = {}
    for index, item in entries:
        ident = item.get("id")
        if ident is None:
            report.error(f"{where} {kind}[{index}]", "brak id")
        elif ident in seen:
            report.error(f"{where} {_label(kind, index, item)}", f"zduplikowane id (pierwsze: {kind}[{seen[ident]}])")
        else:
            seen[ident] = index
    return seen


def _check_scope_conflicts(report, where, entries, kind, extra_dims=None, extra_overlap=None):
    """Equal specificity + overlapping scope = ambiguous choice = error."""
    for i, (index_a, a) in enumerate(entries):
        for index_b, b in entries[i + 1:]:
            dims_a = _scope_dims(a) + ((extra_dims(a),) if extra_dims else ())
            dims_b = _scope_dims(b) + ((extra_dims(b),) if extra_dims else ())
            if dims_a != dims_b:
                continue
            if not _scopes_overlap(a, b):
                continue
            if extra_overlap and not extra_overlap(a, b):
                continue
            report.error(f"{where} {_label(kind, index_b, b)}",
                         f"konflikt z {_label(kind, index_a, a)}: ta sama specyficzność i nakładający się zakres "
                         "— nie wiadomo, którą regułę zastosować")


def _check_literal_rule(report, where, rule, all_rules):
    pattern, flags = rule.get("pattern"), rule.get("flags", "")
    if not isinstance(pattern, str):
        report.error(where, "brak pattern")
        return
    try:
        compiled = adhoc.compile_pattern(pattern, flags)
    except ValueError as exc:
        report.error(where, f"pattern {pattern!r}: {exc}")
        return
    groups = set(compiled.groupindex)
    unknown = groups - set(adhoc.ALLOWED_PARAMS)
    if unknown:
        report.error(where, f"niedozwolone nazwane grupy {sorted(unknown)} (dozwolone: {', '.join(adhoc.ALLOWED_PARAMS)})")
    if {"per_min", "per_hour"} <= groups:
        report.error(where, "wzorzec ma jednocześnie grupy per_min i per_hour")

    effect = rule.get("effect") or {}
    etype = effect.get("type")
    units = rule.get("units") or []
    if etype == "energy" and units != ["kWh"]:
        report.error(where, "efekt \"energy\" wymaga units = [\"kWh\"]")
    if etype == "time_fee":
        if any(unit != "min" for unit in units) and not groups & {"per_min", "per_hour"}:
            report.error(where, "efekt \"time_fee\" dla wpisów innych niż unit=min wymaga w wzorcu grupy "
                                "(?P<per_min>…) albo (?P<per_hour>…) — skąd wziąć stawkę za minutę?")
        if "from_min" in effect and "from_min" in groups:
            report.error(where, "from_min podane jednocześnie w effect i jako grupa wzorca")
        _check_windows(report, f"{where} effect", effect.get("free_windows"))
        to_min = effect.get("to_min")
        if isinstance(to_min, (int, float)) and to_min <= effect.get("from_min", 0):
            report.error(where, "effect.to_min musi być większe niż from_min")
    if etype in ("info", "ignore", "energy") and groups & {"per_min", "per_hour", "cap_pln", "amount", "from_min", "to_min"}:
        report.error(where, f"efekt \"{etype}\" nie używa przechwyconych wartości — usuń nazwane grupy")

    scope_network = rule.get("network_id") if rule.get("network_id", "*") != "*" else None
    scope_operator = (rule.get("operator_ids") or [None])[0]
    for e_index, example in enumerate(rule.get("examples") or []):
        here = f"{where} examples[{e_index}]"
        literal = example.get("literal") if isinstance(example, dict) else None
        if not isinstance(literal, str):
            report.error(here, "brak literal")
            continue
        for unit in units:
            try:
                got_id, got_params = adhoc.match_literal(all_rules, literal, unit, scope_network, scope_operator)
            except (ValueError, KeyError, TypeError):
                got_id, got_params = None, None
            if got_id != rule.get("id"):
                report.error(here, f"literal {literal!r} (unit={unit}) dopasowuje "
                                   + (f"regułę \"{got_id}\"" if got_id else "żadną regułę")
                                   + f" zamiast \"{rule.get('id')}\" (reguły sprawdzane są w kolejności pliku)")
                continue
            expected = example.get("params") or {}
            if not _params_equal(got_params, expected):
                report.error(here, f"literal {literal!r}: params {got_params} ≠ oczekiwane {expected}")
    for c_index, counter in enumerate(rule.get("counter_examples") or []):
        if isinstance(counter, str) and compiled.search(counter.strip()):
            report.error(f"{where} counter_examples[{c_index}]", f"{counter!r} nie powinien pasować do wzorca")


def _params_equal(got, expected):
    if set(got or {}) != set(expected):
        return False
    return all(abs(got[key] - expected[key]) <= 1e-9 for key in expected)


def check_interpretation(report, data, network_ids=None, file_label="adhoc_interpretation.json"):
    """Return the set of literal rule ids."""
    if not isinstance(data, dict):
        report.error(file_label, "oczekiwano obiektu JSON")
        return set()
    if data.get("version") != 2:
        report.error(file_label, "version musi być 2 (kontrakt §4.5 w wersji 2)")
    default = data.get("default")
    if default != {"unit": "min", "as": "unknown"}:
        report.error(file_label, "default musi być {\"unit\": \"min\", \"as\": \"unknown\"}")

    current = data.get("current_price")
    if not isinstance(current, dict):
        report.error(file_label, "brak obiektu current_price")
        current = {}
    if current.get("mode") not in adhoc.CURRENT_PRICE_MODES:
        report.error(f"{file_label} current_price", f"mode musi być jednym z {adhoc.CURRENT_PRICE_MODES}")
    overrides = _items(report, f"{file_label} current_price", current, "overrides") if current else []
    _check_unique(report, f"{file_label} current_price", overrides, "overrides")
    for index, item in overrides:
        _check_scope_ref(report, f"{file_label} current_price {_label('overrides', index, item)}", item, network_ids)
    _check_scope_conflicts(report, f"{file_label} current_price", overrides, "overrides")

    literal_rules = _items(report, file_label, data, "literal_rules")
    lit_ids = _check_unique(report, file_label, literal_rules, "literal_rules")
    plain_rules = [item for _, item in literal_rules]
    for index, rule in literal_rules:
        where = f"{file_label} {_label('literal_rules', index, rule)}"
        _check_scope_ref(report, where, rule, network_ids)
        _check_literal_rule(report, where, rule, plain_rules)

    rules = _items(report, file_label, data, "rules")
    _check_unique(report, file_label, rules, "rules")
    for index, rule in rules:
        where = f"{file_label} {_label('rules', index, rule)}"
        _check_scope_ref(report, where, rule, network_ids)
        if rule.get("as") in ("idle", "time"):
            for key in ("from_min", "clock", "increment_min", "free_windows"):
                if key not in rule:
                    report.error(where, f"reguła \"as\": \"{rule.get('as')}\" wymaga pola {key}")
        to_min = rule.get("to_min")
        if isinstance(to_min, (int, float)) and to_min <= rule.get("from_min", 0):
            report.error(where, "to_min musi być większe niż from_min")
        _check_windows(report, where, rule.get("free_windows"))
    _check_scope_conflicts(
        report, file_label, rules, "rules",
        extra_dims=lambda r: r.get("current", "any") != "any",
        extra_overlap=lambda a, b: a.get("current", "any") == b.get("current", "any"),
    )

    variants = _items(report, file_label, data, "kwh_variants")
    _check_unique(report, file_label, variants, "kwh_variants")
    for index, item in variants:
        _check_scope_ref(report, f"{file_label} {_label('kwh_variants', index, item)}", item, network_ids)
    _check_scope_conflicts(report, file_label, variants, "kwh_variants")
    return set(lit_ids)


# --------------------------------------------------------------------------
# tariffs.json
# --------------------------------------------------------------------------

def rule_specificity(match):
    """PLAN §4.6: 16·pool_ids + 8·network ≠ * + 4·current ≠ any + 2·connector_types + 1·power range."""
    return (
        16 * (match.get("pool_ids") is not None)
        + 8 * (match.get("networks") != "*")
        + 4 * (match.get("current", "any") != "any")
        + 2 * (match.get("connector_types") is not None)
        + 1 * (match.get("power_kw_min") is not None or match.get("power_kw_max") is not None)
    )


def _sets_overlap(a, b):
    """None = unrestricted."""
    if a is None or b is None:
        return True
    return bool(set(a) & set(b))


def rules_overlap(match_a, match_b):
    """Can one (point, current, connector) satisfy both matches?"""
    net_a, net_b = match_a.get("networks"), match_b.get("networks")
    if net_a != "*" and net_b != "*" and not set(net_a) & set(net_b):
        return False
    cur_a, cur_b = match_a.get("current", "any"), match_b.get("current", "any")
    if "any" not in (cur_a, cur_b) and cur_a != cur_b:
        return False
    if not _sets_overlap(match_a.get("connector_types"), match_b.get("connector_types")):
        return False
    pools_a, pools_b = match_a.get("pool_ids"), match_b.get("pool_ids")
    excluded = set(match_a.get("exclude_pool_ids") or []) | set(match_b.get("exclude_pool_ids") or [])
    if pools_a is not None and pools_b is not None:
        if not (set(pools_a) & set(pools_b)) - excluded:
            return False
    elif pools_a is not None and not set(pools_a) - excluded:
        return False
    elif pools_b is not None and not set(pools_b) - excluded:
        return False
    inf = float("inf")
    low = max(match_a.get("power_kw_min") or -inf, match_b.get("power_kw_min") or -inf)
    high = min(_none_to(match_a.get("power_kw_max"), inf), _none_to(match_b.get("power_kw_max"), inf))
    return low < high


def _none_to(value, default):
    return default if value is None else value


def _check_rule(report, where, rule, network_ids, tariff_ids, tariff_kind, kinds):
    match = rule.get("match")
    if not isinstance(match, dict):
        report.error(where, "brak obiektu match")
        return
    networks = match.get("networks")
    if networks != "*":
        if not isinstance(networks, list) or not networks:
            report.error(where, "match.networks musi być \"*\" albo niepustą listą id sieci")
        elif network_ids is not None:
            for net in networks:
                if net not in network_ids:
                    report.error(where, f"match.networks: sieć \"{net}\" nie istnieje w networks.json")
    if match.get("schedule") is not None:
        report.error(where, "match.schedule musi być null w MVP (PLAN §4.6)")
    for key in ("connector_types",):
        values = match.get(key)
        if values is not None:
            bad = [v for v in values if v not in CONNECTOR_TYPES]
            if bad:
                report.error(where, f"match.connector_types: nieznane typy {bad} (dozwolone: {', '.join(CONNECTOR_TYPES)})")
    low, high = match.get("power_kw_min"), match.get("power_kw_max")
    if isinstance(low, (int, float)) and isinstance(high, (int, float)) and low >= high:
        report.error(where, f"przedział mocy [{low}, {high}) jest pusty (power_kw_min musi być < power_kw_max)")
    if match.get("current") not in ("AC", "DC", "any"):
        report.error(where, "match.current musi być \"AC\", \"DC\" albo \"any\"")

    energy = rule.get("energy") or {}
    etype = energy.get("type")
    if etype not in ENERGY_TYPES:
        report.error(where, f"nieznany energy.type {etype!r}")
    if tariff_kind == "adhoc_override" and etype != "fixed_per_kwh":
        report.error(where, "taryfa adhoc_override może mieć tylko energy.type = \"fixed_per_kwh\" "
                            "(zastępuje cenę ad hoc, więc nie może od niej zależeć)")
    if etype == "percent_of_tariff":
        base = energy.get("base_tariff")
        if base in RESERVED_TARIFF_IDS:
            report.error(where, "base_tariff \"adhoc\" jest niedozwolone — użyj percent_of_adhoc")
        elif base not in tariff_ids:
            report.error(where, f"base_tariff \"{base}\" nie istnieje w tariffs.json")
        elif kinds.get(base) == "adhoc_override":
            report.error(where, f"base_tariff \"{base}\" jest taryfą adhoc_override — użyj percent_of_adhoc")
    if etype == "adhoc_plus":
        low_p, high_p = energy.get("min"), energy.get("max")
        if isinstance(low_p, (int, float)) and isinstance(high_p, (int, float)) and low_p > high_p:
            report.error(where, "energy.min > energy.max")
    if rule.get("adhoc_time_fees") not in ("inherit", "ignore"):
        report.error(where, "adhoc_time_fees jest wymagane: \"inherit\" albo \"ignore\"")
    for f_index, fee in enumerate(rule.get("time_fees") or []):
        here = f"{where} time_fees[{f_index}]"
        if not isinstance(fee, dict):
            report.error(here, "oczekiwano obiektu")
            continue
        to_min = fee.get("to_min")
        if isinstance(to_min, (int, float)) and to_min <= (fee.get("from_min") or 0):
            report.error(here, "to_min musi być większe niż from_min")
        _check_windows(report, here, fee.get("free_windows"))


def check_tariffs(report, data, network_ids=None, file_label="tariffs.json"):
    entries = _items(report, file_label, data, "tariffs")
    index_by_id = _check_unique(report, file_label, entries, "tariffs")
    tariff_ids = set(index_by_id)
    kinds = {item.get("id"): item.get("kind") for _, item in entries}
    graph = {}
    overrides = []
    for index, tariff in entries:
        where = f"{file_label} {_label('tariffs', index, tariff)}"
        tariff_id = tariff.get("id")
        if tariff_id in RESERVED_TARIFF_IDS:
            report.error(where, "id \"adhoc\" jest zarezerwowane dla syntetycznej taryfy silnika")
        if tariff.get("currency") != "PLN":
            report.error(where, f"currency musi być \"PLN\" (jest {tariff.get('currency')!r})")
        if tariff.get("prices_include_vat") is not True:
            report.error(where, "prices_include_vat musi być true — ceny wpisujemy brutto (PLAN §4.0)")
        valid_from = _parse_date(tariff.get("valid_from"))
        valid_to_raw = tariff.get("valid_to")
        valid_to = _parse_date(valid_to_raw) if valid_to_raw is not None else None
        if valid_from is None:
            report.error(where, f"valid_from {tariff.get('valid_from')!r} nie jest datą RRRR-MM-DD")
        if valid_to_raw is not None and valid_to is None:
            report.error(where, f"valid_to {valid_to_raw!r} nie jest datą RRRR-MM-DD")
        if valid_from and valid_to and valid_from > valid_to:
            report.error(where, f"valid_from ({valid_from}) jest późniejsze niż valid_to ({valid_to})")
        if _parse_date(tariff.get("verified_at")) is None:
            report.error(where, f"verified_at {tariff.get('verified_at')!r} nie jest datą RRRR-MM-DD")
        if tariff.get("kind") in ("payg", "adhoc_override") and tariff.get("monthly_fee") not in (0, 0.0):
            report.error(where, f"taryfa {tariff.get('kind')} nie ma opłaty stałej (monthly_fee musi być 0)")
        if tariff.get("included_kwh") is not None and tariff.get("discount_cap_kwh") is not None:
            report.error(where, "included_kwh i discount_cap_kwh naraz nie są obsługiwane (break-even) — wybierz jedno")
        url = tariff.get("source_url")
        if not isinstance(url, str) or not url.startswith("https://"):
            report.error(where, "source_url musi zaczynać się od https://")
        if tariff.get("kind") == "adhoc_override":
            overrides.append((index, tariff))

        rules = _items(report, where, tariff, "rules")
        if not rules:
            report.error(where, "taryfa musi mieć co najmniej jedną regułę")
        _check_unique(report, where, rules, "rules")
        graph[tariff_id] = set()
        for r_index, rule in rules:
            r_where = f"{where} {_label('rules', r_index, rule)}"
            _check_rule(report, r_where, rule, network_ids, tariff_ids, tariff.get("kind"), kinds)
            energy = rule.get("energy") or {}
            if energy.get("type") == "percent_of_tariff" and energy.get("base_tariff") in tariff_ids:
                graph[tariff_id].add(energy["base_tariff"])
        # Specificity conflicts inside the tariff.
        valid_rules = [(i, r) for i, r in rules if isinstance(r.get("match"), dict)]
        for pos, (i_a, rule_a) in enumerate(valid_rules):
            for i_b, rule_b in valid_rules[pos + 1:]:
                try:
                    same = rule_specificity(rule_a["match"]) == rule_specificity(rule_b["match"])
                    clash = same and rules_overlap(rule_a["match"], rule_b["match"])
                except (TypeError, AttributeError):
                    continue
                if clash:
                    report.error(f"{where} {_label('rules', i_b, rule_b)}",
                                 f"konflikt z {_label('rules', i_a, rule_a)}: równa specyficzność "
                                 f"({rule_specificity(rule_a['match'])}) i nakładające się warunki — silnik nie wie, "
                                 "którą regułę wybrać (PLAN §4.6)")

    for cycle in _find_cycles(graph):
        report.error(file_label, "cykl percent_of_tariff: " + " → ".join(cycle))

    for pos, (i_a, tar_a) in enumerate(overrides):
        for i_b, tar_b in overrides[pos + 1:]:
            if _override_overlap(tar_a, tar_b):
                report.error(f"{file_label} {_label('tariffs', i_b, tar_b)}",
                             f"dwie taryfy adhoc_override mogą dotyczyć tego samego punktu (z {_label('tariffs', i_a, tar_a)})")
    _check_example_mark(report, file_label, entries)
    return tariff_ids


def _override_overlap(tar_a, tar_b):
    for rule_a in tar_a.get("rules") or []:
        for rule_b in tar_b.get("rules") or []:
            try:
                if rules_overlap(rule_a["match"], rule_b["match"]):
                    return True
            except (KeyError, TypeError, AttributeError):
                continue
    return False


def _find_cycles(graph):
    """Return each cycle once as a list of ids (first id repeated at the end)."""
    cycles, seen = [], set()
    state = {}

    def visit(node, path):
        state[node] = "active"
        path.append(node)
        for nxt in sorted(graph.get(node, ())):
            if state.get(nxt) == "active":
                cycle = path[path.index(nxt):] + [nxt]
                key = frozenset(cycle)
                if key not in seen:
                    seen.add(key)
                    cycles.append(cycle)
            elif nxt not in state:
                visit(nxt, path)
        path.pop()
        state[node] = "done"

    for node in sorted(graph):
        if node not in state:
            visit(node, [])
    return cycles


# --------------------------------------------------------------------------
# site data (importer outputs) — consistency beyond the schema
# --------------------------------------------------------------------------

def check_site_data(report, site_dir, network_ids=None, literal_rule_ids=None):
    stations = _load(report, os.path.join(site_dir, "stations.json"))
    dynamic = _load(report, os.path.join(site_dir, "dynamic.json"))
    stats = _load(report, os.path.join(site_dir, "network_stats.json"))
    for name in ("meta.json", "quality.json"):
        _load(report, os.path.join(site_dir, name))
    point_ids = set()
    if isinstance(stations, dict):
        seen_features = set()
        for index, feature in enumerate(stations.get("features") or []):
            props = (feature or {}).get("properties") or {}
            where = f"stations.json features[{index}] (id={props.get('id')})"
            key = (props.get("kind"), props.get("id"))
            if key in seen_features:
                report.error(where, f"zduplikowana Feature {key}")
            seen_features.add(key)
            if props.get("kind") == "pool" and props.get("id") != props.get("pool_id"):
                report.error(where, "dla kind=pool id musi być równe pool_id")
            if props.get("kind") == "station" and props.get("station_ids") != [props.get("id")]:
                report.error(where, "dla kind=station station_ids musi być [id]")
            if network_ids is not None and props.get("network_id") not in network_ids | {None}:
                report.error(where, f"network_id \"{props.get('network_id')}\" nie istnieje w networks.json")
            for point in props.get("points") or []:
                pid = point.get("id")
                here = f"{where} punkt {pid}"
                if pid in point_ids:
                    report.error(here, "punkt występuje w więcej niż jednej Feature")
                point_ids.add(pid)
                connectors = point.get("connectors") or []
                currents = {c.get("current") for c in connectors}
                if set(point.get("currents") or []) != currents:
                    report.error(here, f"currents {point.get('currents')} ≠ prądy złączy {sorted(currents)}")
                max_power = point.get("max_power_kw") or {}
                if set(max_power) != currents:
                    report.error(here, f"klucze max_power_kw {sorted(max_power)} ≠ prądy złączy {sorted(currents)}")
                for cur in currents:
                    powers = [c.get("power_kw") for c in connectors if c.get("current") == cur and c.get("power_kw") is not None]
                    expected = max(powers) if powers else None
                    if max_power.get(cur) != expected:
                        report.error(here, f"max_power_kw.{cur} = {max_power.get(cur)}, a największa moc złącza {cur} to {expected}")
    if isinstance(dynamic, dict):
        dyn_points = dynamic.get("points") or {}
        for key, value in dyn_points.items():
            where = f"dynamic.json points[{key}]"
            if not key.isdigit() or int(key) not in point_ids:
                report.error(where, "punkt nie występuje w stations.json")
            for index, entry in enumerate((value or {}).get("adhoc") or []):
                rule_id = entry.get("lit_rule")
                if rule_id is not None and literal_rule_ids is not None and rule_id not in literal_rule_ids:
                    report.error(f"{where} adhoc[{index}]", f"lit_rule \"{rule_id}\" nie istnieje w adhoc_interpretation.json")
        missing = sorted(pid for pid in point_ids if str(pid) not in dyn_points)
        if missing:
            report.error("dynamic.json", f"brak wpisów dla punktów ze stations.json: {missing[:20]}")
    if isinstance(stats, dict) and network_ids is not None:
        for net in (stats.get("networks") or {}):
            if net not in network_ids:
                report.error("network_stats.json", f"sieć \"{net}\" nie istnieje w networks.json")


# --------------------------------------------------------------------------
# fixtures/pricing-cases.json — embedded data must be valid too
# --------------------------------------------------------------------------

def check_pricing_cases(report, data, file_label="pricing-cases.json"):
    if not isinstance(data, dict) or not isinstance(data.get("shared"), dict):
        report.error(file_label, "brak obiektu shared")
        return
    shared = data["shared"]
    network_ids = check_networks(report, {"networks": shared.get("networks")}, file_label=f"{file_label} shared.networks")
    check_interpretation(report, shared.get("interpretation"), network_ids, file_label=f"{file_label} shared.interpretation")
    check_tariffs(report, {"tariffs": shared.get("tariffs")}, network_ids, file_label=f"{file_label} shared.tariffs")
    ids = set()
    for index, case in enumerate(data.get("cases") or []):
        where = f"{file_label} cases[{index}] (id={case.get('id')})"
        if case.get("id") in ids:
            report.error(where, "zduplikowane id przypadku")
        ids.add(case.get("id"))
        extra = case.get("tariffs")
        if extra is not None and case.get("data_valid", True):
            check_tariffs(report, {"tariffs": extra}, network_ids, file_label=f"{where} tariffs")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _load(report, path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        report.error(os.path.basename(path), f"brak pliku {path}")
    except json.JSONDecodeError as exc:
        report.error(os.path.basename(path), f"niepoprawny JSON: {exc}")
    return None


def _load_operators(report, paths):
    operators = []
    for path in paths or []:
        data = _load(report, path)
        if isinstance(data, dict) and isinstance(data.get("data"), list):
            operators.extend(data["data"])
        elif data is not None:
            report.error(os.path.basename(path), "plik operatorów EIPA musi mieć listę \"data\"")
    return operators


def validate_data_dir(data_dir, operators_paths=(), site_data=None, pricing_cases=None):
    report = Report()
    operators = _load_operators(report, operators_paths)
    networks = _load(report, os.path.join(data_dir, "networks.json"))
    interp = _load(report, os.path.join(data_dir, "adhoc_interpretation.json"))
    tariffs = _load(report, os.path.join(data_dir, "tariffs.json"))
    network_ids = check_networks(report, networks, operators) if networks is not None else None
    literal_ids = check_interpretation(report, interp, network_ids) if interp is not None else None
    if tariffs is not None:
        check_tariffs(report, tariffs, network_ids)
    if site_data:
        check_site_data(report, site_data, network_ids, literal_ids)
    if pricing_cases:
        cases = _load(report, pricing_cases)
        if cases is not None:
            check_pricing_cases(report, cases)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python3 -m importer.validate",
        description="Walidacja reguł danych ręcznych (data/*.json) ponad JSON Schema (PLAN §6 WP1).",
    )
    parser.add_argument("data_dir", help="katalog z networks.json, adhoc_interpretation.json, tariffs.json")
    parser.add_argument("--operators", action="append", default=[],
                        help="operator.json z EIPA (format {\"data\": [...]}) do sprawdzenia konfliktów wzorców nazw; można podać kilka razy")
    parser.add_argument("--site-data", help="katalog z wynikami importera (stations.json, dynamic.json, …) do sprawdzenia spójności")
    parser.add_argument("--pricing-cases", help="fixtures/pricing-cases.json — sprawdź dane osadzone w przypadkach testowych")
    parser.add_argument("--strict", action="store_true",
                        help=f"traktuj wpisy verified_by = \"{EXAMPLE_MARK}\" jako błąd (przed publikacją)")
    args = parser.parse_args(argv)
    if not os.path.isdir(args.data_dir):
        print(f"BŁĄD: {args.data_dir} nie jest katalogiem", file=sys.stderr)
        return 2
    report = validate_data_dir(args.data_dir, args.operators, args.site_data, args.pricing_cases)
    if args.strict:
        marked = [w for w in report.warnings if EXAMPLE_MARK in w]
        report.errors.extend(marked)
        report.warnings = [w for w in report.warnings if w not in marked]
    for message in report.errors:
        print(f"BŁĄD {message}", file=sys.stderr)
    for message in report.warnings:
        print(f"OSTRZEŻENIE {message}")
    status = "OK" if report.ok else "NIEPOPRAWNE"
    print(f"validate {args.data_dir}: {status} — błędy: {len(report.errors)}, ostrzeżenia: {len(report.warnings)}")
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())

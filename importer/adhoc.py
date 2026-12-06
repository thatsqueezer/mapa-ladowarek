"""Ad hoc price helpers shared by the importer (WP2) and the validator (WP1).

Contract: docs/PLAN.md §4.3 and §4.5 (version 2 of `adhoc_interpretation.json`).
Standard library only.

What lives here (Python-only parts of the §4.5 contract):

* `select_current_prices` — EIPA `prices[]` mixes history and variants; the
  current price is the group of entries with the newest `ts` (within
  `window_s` seconds), optionally computed per unit; identical entries are
  de-duplicated.
* `match_literal` — regex matching of `literal` against `literal_rules`
  (pattern and flags kept separately; only Python evaluates them; the browser
  receives the matched rule id and the extracted numbers in `dynamic.json`).

The meaning of a match (its `effect`) is applied by the pricing engine (JS).
"""

import datetime as _dt
import re

# Named groups a literal rule may capture. `per_hour` is converted to
# `per_min` (= per_hour / 60) before it is written to dynamic.json.
ALLOWED_PARAMS = ("per_min", "per_hour", "from_min", "to_min", "cap_pln", "amount")
OUTPUT_PARAMS = ("per_min", "from_min", "to_min", "cap_pln", "amount")

# Only case-insensitive matching is allowed; flags are never written inline.
FLAG_MAP = {"": 0, "i": re.IGNORECASE}

CURRENT_PRICE_MODES = ("latest_group", "latest_group_per_unit")
DEFAULT_WINDOW_S = 60

_INLINE_FLAGS = re.compile(r"\(\?[aiLmsux-]+[:)]")


def compile_pattern(pattern, flags=""):
    """Compile a rule pattern; raise ValueError with a readable message."""
    if flags not in FLAG_MAP:
        raise ValueError(f"nieznana flaga {flags!r} (dozwolone: \"\" albo \"i\")")
    if _INLINE_FLAGS.search(pattern):
        raise ValueError("flagi wpisane w wzorzec, np. (?i) — użyj pola \"flags\"")
    try:
        return re.compile(pattern, FLAG_MAP[flags])
    except re.error as exc:
        raise ValueError(f"niepoprawne wyrażenie regularne: {exc}") from None


def parse_number(text):
    """'2,00' / '2.00' / ' 16.20 ' -> float. Raises ValueError."""
    return float(str(text).strip().replace(",", "."))


def normalize_literal(literal):
    """EIPA literal -> stripped string or None (empty / missing)."""
    if literal is None:
        return None
    text = str(literal).strip()
    return text or None


def extract_params(match):
    """Named groups of a match -> normalized numeric params (OUTPUT_PARAMS)."""
    params = {}
    for name, value in match.groupdict().items():
        if value is None:
            continue
        number = parse_number(value)
        if name == "per_hour":
            params["per_min"] = number / 60
        else:
            params[name] = number
    return params


def scope_matches(rule, network_id, operator_id):
    """Scope of interpretation rules: `network_id` ("*" = any, also no
    network) and optional `operator_ids` (null = any operator)."""
    rule_network = rule.get("network_id", "*")
    if rule_network != "*" and rule_network != network_id:
        return False
    operator_ids = rule.get("operator_ids")
    if operator_ids is not None and operator_id not in operator_ids:
        return False
    return True


def match_literal(literal_rules, literal, unit, network_id, operator_id, compiled=None):
    """Return (rule_id, params) of the first matching literal rule, else (None, None).

    Rules are tried in file order; a rule applies when its scope matches,
    the entry unit is in `units` and the pattern is found (`re.search`) in
    the normalized literal. `compiled` may map rule id -> compiled pattern.
    """
    text = normalize_literal(literal)
    if text is None:
        return None, None
    for rule in literal_rules:
        if unit not in rule.get("units", []):
            continue
        if not scope_matches(rule, network_id, operator_id):
            continue
        regex = (compiled or {}).get(rule["id"]) or compile_pattern(
            rule["pattern"], rule.get("flags", "")
        )
        match = regex.search(text)
        if match:
            return rule["id"], extract_params(match)
    return None, None


def parse_eipa_ts(text):
    """EIPA timestamp ('2026-12-06T10:35:03+01:00') -> aware datetime."""
    value = _dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError(f"znacznik czasu bez strefy: {text!r}")
    return value


def to_utc_z(text):
    """EIPA timestamp -> 'YYYY-MM-DDTHH:MM:SSZ' (UTC)."""
    value = parse_eipa_ts(text).astimezone(_dt.timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def current_price_settings(interpretation, network_id, operator_id):
    """(mode, window_s) for a point, from `current_price` and its overrides.

    The most specific matching override wins (operator_ids > network_id);
    otherwise the global default."""
    config = interpretation.get("current_price") or {}
    mode = config.get("mode", "latest_group")
    window = config.get("window_s", DEFAULT_WINDOW_S)
    best = None
    for override in config.get("overrides", []):
        if not scope_matches(override, network_id, operator_id):
            continue
        rank = (2 if override.get("operator_ids") is not None else 0) + (
            1 if override.get("network_id", "*") != "*" else 0
        )
        if best is None or rank > best[0]:
            best = (rank, override)
    if best is not None:
        mode = best[1].get("mode", mode)
        window = best[1].get("window_s", window)
    return mode, window


def select_current_prices(prices, mode="latest_group", window_s=DEFAULT_WINDOW_S):
    """Reduce EIPA `prices[]` to the current group (history removed).

    * `latest_group`: entries whose `ts` is at most `window_s` seconds older
      than the newest `ts` of the point.
    * `latest_group_per_unit`: the same, computed separately for each `unit`
      (e.g. kWh updated in 2026, per-minute fees last sent in 2024).

    Entries without a parseable `ts` are dropped. Identical entries
    (same price string, unit and normalized literal) are kept once, with the
    newest ts. Original order is preserved.
    """
    if mode not in CURRENT_PRICE_MODES:
        raise ValueError(f"nieznany tryb wyboru ceny bieżącej: {mode!r}")
    parsed = []
    for entry in prices:
        try:
            parsed.append((parse_eipa_ts(entry.get("ts")), entry))
        except (TypeError, ValueError):
            continue
    if not parsed:
        return []

    def newest(group):
        return max(ts for ts, _ in group)

    if mode == "latest_group":
        limit = {None: newest(parsed)}
        key = lambda entry: None  # noqa: E731
    else:
        units = {}
        for ts, entry in parsed:
            units.setdefault(entry.get("unit"), []).append((ts, entry))
        limit = {unit: newest(group) for unit, group in units.items()}
        key = lambda entry: entry.get("unit")  # noqa: E731

    window = _dt.timedelta(seconds=window_s)
    selected = []
    seen = {}
    for ts, entry in parsed:
        if limit[key(entry)] - ts > window:
            continue
        ident = (entry.get("price"), entry.get("unit"), normalize_literal(entry.get("literal")))
        if ident in seen:
            index = seen[ident]
            if ts > parse_eipa_ts(selected[index]["ts"]):
                selected[index] = entry
            continue
        seen[ident] = len(selected)
        selected.append(entry)
    return selected

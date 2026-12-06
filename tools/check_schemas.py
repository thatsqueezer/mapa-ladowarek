"""JSON Schema validation of data/*.json, fixtures/site-data/*.json and the
data embedded in fixtures/pricing-cases.json (docs/PLAN.md §6 WP1).

Uses `jsonschema` (pinned in requirements-dev.txt) — a CI/test tool only,
never a runtime dependency of the importer (PLAN §2, §8 pkt 5).

    python3 tools/check_schemas.py            # skips with a message if jsonschema is missing
    python3 tools/check_schemas.py --require  # CI: missing jsonschema is an error

Exit code: 0 OK (or skipped), 1 validation errors, 2 jsonschema missing with --require.
"""

import argparse
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCHEMAS = os.path.join(REPO, "schemas")

# file name -> schema name, per directory kind
MANUAL = {"networks.json": "networks", "adhoc_interpretation.json": "adhoc_interpretation", "tariffs.json": "tariffs"}
SITE = {"stations.json": "stations", "dynamic.json": "dynamic", "meta.json": "meta",
        "network_stats.json": "network_stats", "quality.json": "quality"}


def load_validators():
    """name -> Draft202012Validator; raises ImportError without jsonschema."""
    import jsonschema  # noqa: PLC0415 — optional, CI/tests only

    validators = {}
    for file_name in sorted(os.listdir(SCHEMAS)):
        if not file_name.endswith(".schema.json"):
            continue
        with open(os.path.join(SCHEMAS, file_name), encoding="utf-8") as handle:
            schema = json.load(handle)
        jsonschema.Draft202012Validator.check_schema(schema)
        validators[file_name[: -len(".schema.json")]] = jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
        )
    return validators


def schema_errors(validator, instance, label):
    """Readable messages: 'label: $.path: message'."""
    out = []
    for error in sorted(validator.iter_errors(instance), key=lambda e: list(e.absolute_path)):
        path = error.json_path
        message = error.message if len(error.message) <= 300 else error.message[:300] + "…"
        out.append(f"{label}: {path}: {message}")
    return out


def documents(data_dir, site_dir, pricing_cases):
    """Yield (label, schema name, instance)."""
    for directory, mapping in ((data_dir, MANUAL), (site_dir, SITE)):
        if not directory:
            continue
        for file_name, schema in mapping.items():
            path = os.path.join(directory, file_name)
            if os.path.exists(path):
                with open(path, encoding="utf-8") as handle:
                    yield os.path.relpath(path, REPO), schema, json.load(handle)
    if pricing_cases and os.path.exists(pricing_cases):
        with open(pricing_cases, encoding="utf-8") as handle:
            cases = json.load(handle)
        label = os.path.relpath(pricing_cases, REPO)
        shared = cases.get("shared", {})
        yield f"{label} shared.networks", "networks", {"networks": shared.get("networks")}
        yield f"{label} shared.interpretation", "adhoc_interpretation", shared.get("interpretation")
        yield f"{label} shared.tariffs", "tariffs", {"tariffs": shared.get("tariffs")}
        for case in cases.get("cases", []):
            where = f"{label} cases[id={case.get('id')}]"
            if case.get("tariffs") is not None and case.get("data_valid", True):
                yield f"{where} tariffs", "tariffs", {"tariffs": case["tariffs"]}
            context = case.get("input", {}).get("context", case.get("input", {}))
            if "adhoc" in context:
                yield f"{where} adhoc", "dynamic", {"points": {"1": {"availability": None, "status": None,
                                                                     "status_ts": None, "adhoc": context["adhoc"]}}}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Walidacja plików JSON względem schemas/*.schema.json (jsonschema, tylko CI/testy).")
    parser.add_argument("--data", default=os.path.join(REPO, "data"))
    parser.add_argument("--site-data", default=os.path.join(REPO, "fixtures", "site-data"))
    parser.add_argument("--pricing-cases", default=os.path.join(REPO, "fixtures", "pricing-cases.json"))
    parser.add_argument("--require", action="store_true", help="brak jsonschema = błąd (CI)")
    args = parser.parse_args(argv)
    try:
        validators = load_validators()
    except ImportError:
        hint = "CI instaluje je z requirements-dev.txt; lokalnie: pip install -r requirements-dev.txt"
        if args.require:
            print(f"BŁĄD: jsonschema nie jest zainstalowane, a walidacja schematów jest wymagana (--require). {hint}",
                  file=sys.stderr)
            return 2
        print(f"POMINIĘTO: jsonschema nie jest zainstalowane — walidacja JSON Schema pominięta ({hint})")
        return 0
    errors, count = [], 0
    for label, schema, instance in documents(args.data, args.site_data, args.pricing_cases):
        count += 1
        errors.extend(schema_errors(validators[schema], instance, label))
    for message in errors:
        print(f"BŁĄD {message}", file=sys.stderr)
    print(f"check_schemas: {count} dokumentów, {len(validators)} schematów, błędy: {len(errors)}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

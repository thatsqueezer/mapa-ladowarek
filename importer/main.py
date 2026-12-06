"""Importer command line interface (docs/PLAN.md §6 WP2).

    python3 -m importer.main --out site/data [--fixtures DIR] [--previous-dir DIR]
        [--only dynamic | --all] [--force-publish]

* without --fixtures the EIPA files are downloaded (key: EIPA_HASH environment
  variable, importer/eipa_client.py); with --fixtures DIR they are read from DIR;
* --previous-dir DIR: the previous publication (stations.json, dynamic.json,
  meta.json, quality.json) for the quality comparison; required by --only dynamic,
  which downloads only the dynamic file and keeps stations.json from DIR;
* --force-publish: write the outputs and exit 0 despite quality blockers
  (quality.json records `force_publish: true`).

Exit codes: 0 OK (outputs written), 1 quality blocker (only quality.json is
written — do not publish), 2 usage / input / data error, 3 EIPA download
error, 4 EIPA hourly limit block (do not retry within this hour).
Nothing is written for codes 2–4.
"""

import argparse
import json
import os
import sys
import tempfile
import time

from importer import config, eipa_client, quality, transform, validate

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_DATA_DIR = os.path.join(REPO, "data")
OUTPUT_FILES = ("stations", "dynamic", "meta", "network_stats", "quality")

EXIT_OK, EXIT_BLOCKED, EXIT_USAGE, EXIT_DOWNLOAD, EXIT_RATE_LIMIT = 0, 1, 2, 3, 4


def log(message):
    print(f"importer: {message}", file=sys.stderr, flush=True)


class UsageError(Exception):
    pass


# --------------------------------------------------------------------------
# manual data (data/networks.json, data/adhoc_interpretation.json)
# --------------------------------------------------------------------------

def load_manual_data(data_dir):
    """Load and validate networks + interpretation; raise UsageError on errors."""
    report = validate.Report()
    docs = {}
    for name in ("networks", "adhoc_interpretation"):
        path = os.path.join(data_dir, f"{name}.json")
        try:
            docs[name] = transform.load_json(path)
        except (OSError, json.JSONDecodeError) as exc:
            raise UsageError(f"{path}: {exc}") from None
    network_ids = validate.check_networks(report, docs["networks"])
    validate.check_interpretation(report, docs["adhoc_interpretation"], network_ids)
    if report.errors:
        raise UsageError("błędy w danych ręcznych (python3 -m importer.validate data/):\n  " + "\n  ".join(report.errors))
    return docs["networks"], docs["adhoc_interpretation"]


# --------------------------------------------------------------------------
# pipeline (used by the CLI, the fixture generator and the tests)
# --------------------------------------------------------------------------

def _finish(stations, dynamic, meta, counters, matcher, interp, generated_at, operator_names,
            previous, force_publish):
    outputs = {"stations": stations, "dynamic": dynamic, "meta": meta,
               "network_stats": transform.build_network_stats(stations, dynamic, matcher, interp, generated_at)}
    outputs["quality"] = quality.build_report(
        outputs, counters, generated_at, operator_names, previous=previous, force_publish=force_publish,
        network_ids=set(matcher.ids), literal_rule_ids=set(interp.compiled))
    return outputs


def run_full(files, networks, interpretation, generated_at, previous=None, force_publish=False):
    """All six EIPA documents -> the five output documents (quality included)."""
    matcher = transform.NetworkMatcher(networks)
    interp = transform.Interpretation(interpretation)
    counters = transform.new_counters()
    stations = transform.build_stations(files, matcher, counters)
    contexts = transform.point_contexts(stations)
    known = {p.get("id") for p in files["point"]["data"] if isinstance(p, dict)}
    now = transform.eipa_now(files["dynamic"], generated_at)
    dynamic = transform.build_dynamic(files["dynamic"], contexts, interp, now, counters, known_point_ids=known)
    eipa_generated = {name: files[name].get("generated") for name in ("operator", "pool", "station", "point", "dynamic")}
    meta = transform.build_meta(generated_at, generated_at, eipa_generated)
    operator_names = {o.get("id"): o.get("name") for o in files["operator"]["data"] if isinstance(o, dict)}
    return _finish(stations, dynamic, meta, counters, matcher, interp, generated_at, operator_names,
                   previous, force_publish)


def run_dynamic_only(dynamic_doc, prev, networks, interpretation, generated_at, previous=None, force_publish=False):
    """EIPA dynamic + previous publication (stations, meta, quality) -> outputs."""
    stations = prev.get("stations")
    if not isinstance(stations, dict) or not isinstance(stations.get("features"), list):
        raise UsageError("--only dynamic wymaga stations.json z poprzedniej publikacji w --previous-dir")
    matcher = transform.NetworkMatcher(networks)
    interp = transform.Interpretation(interpretation)
    counters = transform.new_counters()
    prev_quality = prev.get("quality") or {}
    for key in ("non_electric_stations", "points_without_electric_connector"):
        value = (prev_quality.get("filtered") or {}).get(key)
        counters[key] = value if isinstance(value, int) and value >= 0 else 0
    contexts = transform.point_contexts(stations)
    now = transform.eipa_now(dynamic_doc, generated_at)
    dynamic = transform.build_dynamic(dynamic_doc, contexts, interp, now, counters, known_point_ids=None)
    prev_meta = prev.get("meta") or {}
    eipa_generated = dict(prev_meta.get("eipa_generated") or {})
    eipa_generated["dynamic"] = dynamic_doc.get("generated")
    meta = transform.build_meta(prev_meta.get("stations_generated_at") or generated_at, generated_at, eipa_generated)
    operator_names = {}
    for feature in stations["features"]:
        props = feature["properties"]
        operator_names.setdefault(props["operator_id"], props.get("operator_name"))
    for item in prev_quality.get("unmapped_operators_top") or []:
        if isinstance(item, dict) and item.get("name"):
            operator_names[item.get("operator_id")] = item["name"]
    return _finish(stations, dynamic, meta, counters, matcher, interp, generated_at, operator_names,
                   previous, force_publish)


# --------------------------------------------------------------------------
# I/O
# --------------------------------------------------------------------------

def load_previous(directory):
    """Previous publication documents (missing files -> None)."""
    out = {}
    for name in OUTPUT_FILES:
        path = os.path.join(directory, f"{name}.json")
        try:
            out[name] = transform.load_json(path)
        except FileNotFoundError:
            out[name] = None
        except (OSError, json.JSONDecodeError) as exc:
            log(f"ostrzeżenie: nie można odczytać {path} ({exc}) — pomijam")
            out[name] = None
    return out


def dumps(document, pretty=False):
    if pretty:
        return json.dumps(document, ensure_ascii=False, indent=1) + "\n"
    return json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n"


def write_atomic(path, content):
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
        os.chmod(tmp, 0o644)  # mkstemp creates 0600; published files must be world-readable
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def download(resources, save_raw=None, client=None):
    client = client or eipa_client.EipaClient(log=log)
    files = {}
    for resource in resources:
        document, _ = client.fetch(resource)
        files[resource] = document
        if save_raw:
            os.makedirs(save_raw, exist_ok=True)
            write_atomic(os.path.join(save_raw, f"{resource}.json"), dumps(document))
    return files


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def build_parser():
    parser = argparse.ArgumentParser(
        prog="python3 -m importer.main",
        description="Import EIPA → site/data/*.json (PLAN §4.2–4.3, §6 WP2).",
        epilog="Kody wyjścia: 0 OK, 1 blokada jakości (zapisano tylko quality.json), 2 błąd użycia/danych, "
               "3 błąd pobierania EIPA, 4 blokada limitu EIPA.")
    parser.add_argument("--out", required=True, help="katalog wyjściowy (np. site/data)")
    parser.add_argument("--fixtures", metavar="DIR", help="czytaj pliki EIPA z katalogu zamiast pobierać")
    parser.add_argument("--previous-dir", metavar="DIR", help="poprzednia publikacja (porównanie jakości; wymagane z --only dynamic)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--only", choices=["dynamic"], help="tylko ceny i statusy (stations.json z --previous-dir)")
    mode.add_argument("--all", action="store_true", help="pełny import (domyślnie)")
    parser.add_argument("--force-publish", action="store_true", help="zapisz wyniki mimo blokad jakości (kod 0)")
    parser.add_argument("--data-dir", default=DEFAULT_DATA_DIR, help="katalog z networks.json i adhoc_interpretation.json")
    parser.add_argument("--save-raw", metavar="DIR", help="zapisz pobrane pliki EIPA do katalogu (tylko bez --fixtures)")
    parser.add_argument("--generated-at", metavar="UTC", help="znacznik czasu importu RRRR-MM-DDTGG:MM:SSZ (testy, fixtures)")
    parser.add_argument("--pretty", action="store_true", help="JSON z wcięciami (domyślnie zwarty)")
    return parser


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return EXIT_USAGE if exc.code else EXIT_OK
    started = time.monotonic()
    try:
        return _run(args, started)
    except UsageError as exc:
        log(f"BŁĄD: {exc}")
        return EXIT_USAGE
    except transform.InputError as exc:
        log(f"BŁĄD danych wejściowych: {exc}")
        return EXIT_USAGE
    except eipa_client.EipaRateLimitError as exc:
        log(f"BLOKADA LIMITU EIPA: {exc}")
        return EXIT_RATE_LIMIT
    except eipa_client.EipaError as exc:
        log(f"BŁĄD POBIERANIA EIPA: {exc}")
        return EXIT_DOWNLOAD


def _run(args, started):
    generated_at = args.generated_at or transform.utc_now_z()
    if not quality._UTC.match(generated_at):  # noqa: SLF001 — same pattern as the schemas
        raise UsageError(f"--generated-at {generated_at!r}: oczekiwano RRRR-MM-DDTGG:MM:SSZ")
    if args.save_raw and args.fixtures:
        raise UsageError("--save-raw działa tylko przy pobieraniu z EIPA (bez --fixtures)")
    networks, interpretation = load_manual_data(args.data_dir)
    prev = load_previous(args.previous_dir) if args.previous_dir else {}
    previous = quality.previous_summary(prev.get("stations"), prev.get("dynamic")) if prev else None
    if args.previous_dir and previous is None:
        log(f"ostrzeżenie: brak stations.json w {args.previous_dir} — porównanie z poprzednią publikacją pominięte")

    if args.only == "dynamic":
        if not args.previous_dir:
            raise UsageError("--only dynamic wymaga --previous-dir (stations.json poprzedniej publikacji)")
        if args.fixtures:
            files = transform.load_eipa_dir(args.fixtures, ("dynamic",))
        else:
            files = download(("dynamic",), args.save_raw)
        outputs = run_dynamic_only(files["dynamic"], prev, networks, interpretation, generated_at,
                                   previous=previous, force_publish=args.force_publish)
    else:
        if args.fixtures:
            files = transform.load_eipa_dir(args.fixtures)
        else:
            files = download(config.STATIC_RESOURCES + (config.DYNAMIC_RESOURCE,), args.save_raw)
        outputs = run_full(files, networks, interpretation, generated_at,
                           previous=previous, force_publish=args.force_publish)

    report = outputs["quality"]
    os.makedirs(args.out, exist_ok=True)
    publish = report["ok"] or args.force_publish
    names = OUTPUT_FILES if publish else ("quality",)
    sizes = {}
    for name in names:
        content = dumps(outputs[name], args.pretty)
        write_atomic(os.path.join(args.out, f"{name}.json"), content)
        sizes[name] = len(content.encode("utf-8"))

    counts = report["counts"]
    log(f"lokalizacje {counts['features']}, punkty {counts['points']}, z ceną ad hoc "
        f"{report['shares_pct']['points_with_adhoc_price']}%, ze statusem {report['shares_pct']['points_with_status']}%, "
        f"podejrzane: lokalizacje {report['suspect']['locations']}, ceny {report['suspect']['prices']}")
    for item in report["warnings"]:
        log(f"ostrzeżenie [{item['code']}]: {item['message']}")
    for item in report["blockers"]:
        log(f"BLOKADA [{item['code']}]: {item['message']}")
    log("zapisano " + ", ".join(f"{n}.json ({s / 1e6:.2f} MB)" for n, s in sizes.items())
        + f" do {args.out} w {time.monotonic() - started:.1f} s")
    if not report["ok"] and not args.force_publish:
        log("import ZABLOKOWANY przez kontrolę jakości — nie publikować (zapisano tylko quality.json)")
        return EXIT_BLOCKED
    if not report["ok"]:
        log("publikacja WYMUSZONA (--force-publish) mimo blokad")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())

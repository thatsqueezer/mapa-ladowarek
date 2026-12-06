"""List EIPA operators by number of points, marking those mapped to networks (PLAN §6 WP2, WP3).

The counts are the points the importer puts on the map (electric, not
suspended, with a connector), so they match quality.json. Input: EIPA files
saved by the importer (`--save-raw DIR`) or any directory with operator.json,
pool.json, station.json, point.json and dictionary.json.

    python3 -m importer.list_operators --eipa-dir DIR [--data-dir data] [--format text|csv|json]
        [--limit N] [--unmapped-only] [--all]

Columns: rank, operator id, points, pools, network id (empty = not mapped),
operator name. Standard library only.
"""

import argparse
import csv
import io
import json
import os
import sys

from importer import main as importer_main
from importer import transform


def operator_rows(files, networks):
    """[{operator_id, name, short_name, points, pools, network_id}] sorted by points desc, id."""
    matcher = transform.NetworkMatcher(networks)
    counters = transform.new_counters()
    stations = transform.build_stations(files, matcher, counters)
    stats = {}
    for feature in stations["features"]:
        props = feature["properties"]
        item = stats.setdefault(props["operator_id"], {"points": 0, "pools": set()})
        item["points"] += len(props["points"])
        item["pools"].add(props["pool_id"])
    rows = []
    for operator in files["operator"]["data"]:
        if not isinstance(operator, dict) or not isinstance(operator.get("id"), int):
            continue
        item = stats.get(operator["id"], {"points": 0, "pools": set()})
        rows.append({"operator_id": operator["id"], "name": operator.get("name"), "short_name": operator.get("short_name"),
                     "points": item["points"], "pools": len(item["pools"]),
                     "network_id": matcher.match(operator["id"], operator.get("name"))})
    known = {row["operator_id"] for row in rows}
    for op_id, item in stats.items():  # pools of operators missing from operator.json
        if op_id not in known:
            rows.append({"operator_id": op_id, "name": None, "short_name": None, "points": item["points"],
                         "pools": len(item["pools"]), "network_id": matcher.match(op_id, None)})
    rows.sort(key=lambda row: (-row["points"], row["operator_id"]))
    for rank, row in enumerate(rows, 1):
        row["rank"] = rank
    return rows


def render(rows, fmt):
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=1) + "\n"
    if fmt == "csv":
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["rank", "operator_id", "points", "pools", "network_id", "name", "short_name"])
        for row in rows:
            writer.writerow([row["rank"], row["operator_id"], row["points"], row["pools"], row["network_id"] or "",
                             row["name"] or "", row["short_name"] or ""])
        return out.getvalue()
    lines = [f"{'#':>4} {'id':>6} {'punkty':>7} {'bazy':>5}  {'sieć':<12} nazwa"]
    for row in rows:
        lines.append(f"{row['rank']:>4} {row['operator_id']:>6} {row['points']:>7} {row['pools']:>5}  "
                     f"{row['network_id'] or '—':<12} {row['name'] or '(brak w operator.json)'}")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python3 -m importer.list_operators", description=__doc__.split("\n\n")[0])
    parser.add_argument("--eipa-dir", required=True, help="katalog z plikami EIPA (np. zapisanymi przez --save-raw)")
    parser.add_argument("--data-dir", default=importer_main.DEFAULT_DATA_DIR, help="katalog z networks.json")
    parser.add_argument("--format", choices=["text", "csv", "json"], default="text")
    parser.add_argument("--limit", type=int, default=None, help="tylko N pierwszych wierszy")
    parser.add_argument("--unmapped-only", action="store_true", help="tylko operatorzy bez sieci")
    parser.add_argument("--all", action="store_true", help="także operatorzy bez punktów na mapie")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code else 0
    try:
        files = transform.load_eipa_dir(args.eipa_dir, ("dictionary", "operator", "pool", "station", "point"))
        networks = transform.load_json(os.path.join(args.data_dir, "networks.json"))
    except (transform.InputError, OSError, ValueError) as exc:
        print(f"BŁĄD: {exc}", file=sys.stderr)
        return 2
    rows = operator_rows(files, networks)
    if not args.all:
        rows = [row for row in rows if row["points"] > 0]
    if args.unmapped_only:
        rows = [row for row in rows if row["network_id"] is None]
    if args.limit is not None:
        rows = rows[: args.limit]
    sys.stdout.write(render(rows, args.format))
    return 0


if __name__ == "__main__":
    sys.exit(main())

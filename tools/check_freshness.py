"""Age of the published data from meta.json (docs/PLAN.md §6 WP6, WP6b).

    python3 tools/check_freshness.py previous/meta.json --max-age-hours 48
    python3 tools/check_freshness.py previous/meta.json --field stations_generated_at --max-age-hours 24

Exit code: 0 fresh, 1 older than --max-age-hours, 2 meta.json missing or invalid.
Prints one line (Polish) with the age; with GITHUB_OUTPUT set, also writes
`fresh=true|false|unknown`, `age_hours=<n>` and `generated_at=<value>`.
"""

import argparse
import datetime as dt
import json
import os
import re
import sys

UTC_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
EXIT_FRESH, EXIT_STALE, EXIT_UNKNOWN = 0, 1, 2


def parse_utc(value):
    if not isinstance(value, str) or not UTC_RE.match(value):
        raise ValueError(f"oczekiwano RRRR-MM-DDTGG:MM:SSZ, jest {value!r}")
    return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def age_hours(meta_path, field, now):
    """(age in hours, raw value); raises OSError/ValueError."""
    with open(meta_path, encoding="utf-8") as handle:
        meta = json.load(handle)
    if not isinstance(meta, dict):
        raise ValueError("meta.json nie jest obiektem")
    value = meta.get(field)
    generated = parse_utc(value)
    return (now - generated).total_seconds() / 3600, value


def write_outputs(**values):
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Sprawdza wiek danych w meta.json.")
    parser.add_argument("meta", help="ścieżka do meta.json")
    parser.add_argument("--field", default="stations_generated_at",
                        choices=["stations_generated_at", "dynamic_generated_at"])
    parser.add_argument("--max-age-hours", type=float, required=True)
    parser.add_argument("--now", help="bieżący czas RRRR-MM-DDTGG:MM:SSZ (testy)")
    args = parser.parse_args(argv)
    now = parse_utc(args.now) if args.now else dt.datetime.now(dt.timezone.utc)
    try:
        hours, value = age_hours(args.meta, args.field, now)
    except FileNotFoundError:
        print(f"check_freshness: brak {args.meta} — nie da się ocenić świeżości (brak publikacji?)")
        write_outputs(fresh="unknown", age_hours="", generated_at="")
        return EXIT_UNKNOWN
    except (OSError, ValueError) as exc:  # json.JSONDecodeError is a ValueError
        print(f"check_freshness: niepoprawny {args.meta}: {exc}")
        write_outputs(fresh="unknown", age_hours="", generated_at="")
        return EXIT_UNKNOWN
    fresh = hours <= args.max_age_hours
    print(f"check_freshness: {args.field} = {value}, wiek {hours:.1f} h, próg {args.max_age_hours:g} h — "
          + ("aktualne" if fresh else "NIEŚWIEŻE"))
    write_outputs(fresh="true" if fresh else "false", age_hours=f"{hours:.1f}", generated_at=value)
    return EXIT_FRESH if fresh else EXIT_STALE


if __name__ == "__main__":
    sys.exit(main())

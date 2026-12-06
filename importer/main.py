"""Importer command line interface.

Planned usage (docs/PLAN.md §6 WP2):
    python -m importer.main --out site/data [--fixtures DIR]
        [--previous-dir DIR] [--only dynamic|--all] [--force-publish]

WP2 — to do.
"""

import sys


def main(argv=None):
    """Entry point placeholder; the real CLI is implemented in WP2."""
    print("importer: not implemented yet (WP2)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

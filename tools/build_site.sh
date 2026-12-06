#!/usr/bin/env bash
# Assemble the static site skeleton (docs/DECISIONS.md D-035, D-038):
#   SITE/      = web/ without development files (D-011)
#   SITE/data/ = manual data/*.json (tariffs, networks, adhoc_interpretation)
# The importer output (stations, dynamic, meta, network_stats, quality) is added
# afterwards by `python3 -m importer.main --out SITE/data ...`:
#   - `make site` runs it on fixtures,
#   - .github/workflows/publish.yml runs it on real EIPA data.
#
# Usage: tools/build_site.sh [SITE]   (default: site; relative to the repository root)
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SITE="${1-site}"

# Development files in web/ that are never published.
EXCLUDE=(tests package.json README.md)
# Manual data files published with the site.
MANUAL_DATA=(tariffs.json networks.json adhoc_interpretation.json)

case "$SITE" in
  '' | / | . | .. | ./ | ../ | "$REPO" | "$REPO/")
    echo "build_site: refusing SITE='$SITE'" >&2
    exit 2
    ;;
esac

cd "$REPO"
rm -rf -- "$SITE"
mkdir -p -- "$SITE/data"
cp -R web/. "$SITE/"
for name in "${EXCLUDE[@]}"; do
  rm -rf -- "${SITE:?}/$name"
done
for name in "${MANUAL_DATA[@]}"; do
  cp "data/$name" "$SITE/data/"
done
echo "build_site: $SITE/ (web/ + data/: ${MANUAL_DATA[*]})"

#!/usr/bin/env bash
# Import step of .github/workflows/publish.yml (docs/PLAN.md §6 WP6, D-030, D-040).
#
# Runs the importer into $OUT (site/data), compares with $PREVIOUS_DIR and maps
# its exit code to a status for the later steps (issue "Import nieudany"):
#
#   code  status       meaning (importer/README.md)
#   0     ok           5 files written (quality.ok may be false with --force-publish: "forced")
#   1     blocked      quality block, only quality.json written — do not publish
#   2     usage        usage error, invalid input or manual data
#   3     download     EIPA download error
#   4     rate_limit   EIPA rate limit — do not retry within this hour
#   *     crash        anything else (also exit 1 without quality.json = uncaught exception)
#
# Environment:
#   IMPORT_MODE    all (default) | dynamic  (WP6b; falls back to all when the previous
#                  stations.json is missing or older than FULL_IMPORT_MAX_AGE_HOURS)
#   FORCE_PUBLISH  true|1 -> --force-publish
#   OUT            output directory (default site/data)
#   PREVIOUS_DIR   previous publication (default previous)
#   FULL_IMPORT_MAX_AGE_HOURS  default 24 (PLAN §6 WP6b)
#   IMPORTER       importer command (default "python3 -m importer.main"; tests use a fake)
#   EIPA_HASH      read by the importer only; never printed here
#   GITHUB_OUTPUT  if set: code=, status=, mode= are appended
#
# Exit code: the importer's exit code (non-zero fails the step and stops the deploy).
set -uo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

OUT="${OUT:-site/data}"
PREVIOUS_DIR="${PREVIOUS_DIR:-previous}"
MODE="${IMPORT_MODE:-all}"
MAX_AGE="${FULL_IMPORT_MAX_AGE_HOURS:-24}"
read -r -a IMPORTER_CMD <<< "${IMPORTER:-python3 -m importer.main}"

output() {
  if [ -n "${GITHUB_OUTPUT:-}" ]; then
    printf '%s=%s\n' "$1" "$2" >> "$GITHUB_OUTPUT"
  fi
}

case "$MODE" in
  all | "") MODE=all ;;
  dynamic)
    if [ ! -f "$PREVIOUS_DIR/stations.json" ]; then
      echo "publish_import: brak $PREVIOUS_DIR/stations.json — zamiast --only dynamic pełny import"
      MODE=all
    elif ! python3 tools/check_freshness.py "$PREVIOUS_DIR/meta.json" \
        --field stations_generated_at --max-age-hours "$MAX_AGE" > /dev/null; then
      echo "publish_import: stacje starsze niż $MAX_AGE h (albo brak meta.json) — zamiast --only dynamic pełny import"
      MODE=all
    fi
    ;;
  *)
    echo "::error::publish_import: nieznany IMPORT_MODE='$MODE' (dozwolone: all, dynamic)"
    output code 2
    output status usage
    output mode "$MODE"
    exit 2
    ;;
esac

args=(--out "$OUT" --previous-dir "$PREVIOUS_DIR")
if [ "$MODE" = dynamic ]; then
  args+=(--only dynamic)
else
  args+=(--all)
fi
case "${FORCE_PUBLISH:-}" in
  true | 1) args+=(--force-publish) ;;
esac

mkdir -p "$OUT"
rm -f "$OUT/quality.json"
echo "publish_import: tryb $MODE: ${IMPORTER_CMD[*]} ${args[*]}"
"${IMPORTER_CMD[@]}" "${args[@]}"
code=$?

case "$code" in
  0)
    status=ok
    if python3 - "$OUT/quality.json" <<'EOF'
import json, sys
try:
    quality = json.load(open(sys.argv[1], encoding="utf-8"))
except (OSError, ValueError):
    sys.exit(1)
sys.exit(0 if quality.get("ok") is False and quality.get("force_publish") is True else 1)
EOF
    then
      status=forced
      echo "::warning::Publikacja WYMUSZONA (force_publish) mimo blokad jakości — zob. quality.json"
    fi
    ;;
  1)
    if [ -f "$OUT/quality.json" ]; then
      status=blocked
      echo "::error::Import zablokowany przez kontrolę jakości (kod 1) — brak publikacji; szczegóły w quality.json"
    else
      status=crash
      echo "::error::Importer zakończył się kodem 1 bez quality.json (nieobsłużony wyjątek?) — brak publikacji"
    fi
    ;;
  2)
    status=usage
    echo "::error::Błąd użycia, plików wejściowych albo danych ręcznych (kod 2) — brak publikacji"
    ;;
  3)
    status=download
    echo "::error::Błąd pobierania EIPA (kod 3) — brak publikacji"
    ;;
  4)
    status=rate_limit
    echo "::error::Blokada limitu EIPA (kod 4) — brak publikacji; nie uruchamiać ponownie w tej godzinie"
    ;;
  *)
    status=crash
    echo "::error::Importer zakończył się nieoczekiwanym kodem $code — brak publikacji"
    ;;
esac

output code "$code"
output status "$status"
output mode "$MODE"
exit "$code"

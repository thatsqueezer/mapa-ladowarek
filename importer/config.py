"""Importer configuration: EIPA access limits, quality thresholds, sanity ranges.

docs/PLAN.md §6 WP2, docs/EIPA_ACCESS.md. Values marked "calibrate" were set
from the first real download (F0, docs/eipa-snapshot/report.json) and should
be re-checked after the first weeks of daily imports (skalibrować po
pierwszych tygodniach importu dobowego).

Secrets are never stored here: the EIPA key is read only from the EIPA_HASH
environment variable (importer/eipa_client.py).
"""

import os

# --------------------------------------------------------------------------
# EIPA access (docs/EIPA_ACCESS.md)
# --------------------------------------------------------------------------

EIPA_URL = "https://eipa.udt.gov.pl/reader/export-data/{resource}/{key}"
EIPA_KEY_ENV = "EIPA_HASH"
STATIC_RESOURCES = ("dictionary", "operator", "pool", "station", "point")
DYNAMIC_RESOURCE = "dynamic"
RESOURCES = STATIC_RESOURCES + (DYNAMIC_RESOURCE,)

# Socket timeout per request (urllib: connect and each read). The biggest file
# (dynamic, ~9 MB) took ~2 s in F0. Calibrate.
TIMEOUT_S = 120
# Static files: 10 downloads/h (assumed shared by all five) — never retried.
STATIC_MAX_RETRIES = 0
# Dynamic file: 240 downloads/h — at most 2 retries after transient errors.
DYNAMIC_MAX_RETRIES = 2
RETRY_DELAYS_S = (15, 60)
# A response bigger than this is treated as an error (F0: max 9.1 MB). Calibrate.
MAX_RESPONSE_BYTES = 200 * 1024 * 1024
USER_AGENT = "mapa-ladowarek-importer/1.0 (+https://github.com/thatsqueezer/mapa-ladowarek)"

# --------------------------------------------------------------------------
# Quality: blocking checks (PLAN §6 WP2)
# --------------------------------------------------------------------------


def _env_number(name, default):
    """Numeric override from the environment (e.g. QUALITY_MAX_DROP_PCT=15)."""
    value = os.environ.get(name)
    if value is None or value.strip() == "":
        return default
    try:
        return float(value)
    except ValueError:
        raise ValueError(f"zmienna {name}={value!r} nie jest liczbą") from None


# Block when the number of map locations (features) dropped by more than this
# many percent compared with --previous-dir. Calibrate.
QUALITY_MAX_DROP_PCT = _env_number("QUALITY_MAX_DROP_PCT", 10)
# Block when the share of points with a status dropped by more than this many
# percentage points compared with --previous-dir. Calibrate.
QUALITY_MAX_STATUS_DROP_PP = _env_number("QUALITY_MAX_STATUS_DROP_PP", 20)

# --------------------------------------------------------------------------
# Quality: `suspect` flags (no block) and transform constants
# --------------------------------------------------------------------------

POLAND_LAT = (49.0, 54.9)
POLAND_LON = (14.1, 24.2)
KWH_PRICE_RANGE = (0.5, 6.0)   # PLN/kWh; calibrate
MIN_PRICE_RANGE = (0.0, 3.0)   # PLN/min; calibrate
MAX_PRICE_AGE_DAYS = 365       # price `ts` older than this (vs EIPA dynamic `generated`) is suspect
SEPARATE_STATION_M = 200       # station with own coordinates farther from its pool = separate Feature
# Type 2 with attached cable, Tesla-specific and other ambiguous connectors are
# DC above this power when charging_solutions do not decide (docs/DECISIONS.md).
AC_MAX_POWER_KW = 43
UNMAPPED_TOP_N = 30

# Text limits from schemas/stations.schema.json and dynamic.schema.json;
# longer EIPA texts are truncated (with "…").
MAX_NAME_LEN = 500
MAX_TEXT_LEN = 2000
MAX_LITERAL_LEN = 500

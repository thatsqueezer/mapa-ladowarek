"""EIPA download client.

Planned behaviour (docs/PLAN.md §6 WP2, docs/EIPA_ACCESS.md): key read only
from the EIPA_HASH environment variable, timeouts, no automatic retries for
static files (10 downloads/h), at most 2 retries for `dynamic`, stop without
publishing on a rate-limit block, URLs masked in logs.

WP2 — to do.
"""

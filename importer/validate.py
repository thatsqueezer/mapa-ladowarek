"""Validation of manually maintained data beyond JSON Schema.

Planned checks (docs/PLAN.md §6 WP1): unique ids, operator matching conflicts,
references (`networks`, `base_tariff`), `percent_of_tariff` cycles, rule
specificity conflicts, valid_from <= valid_to, currency/VAT/schedule.

WP1 — to do. In WP0 `make test` only checks that data/*.json is valid JSON.
"""

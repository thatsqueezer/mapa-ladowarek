# Single entry point for all checks: `make test` (docs/PLAN.md §3, §6 WP0/WP1).
# Runtime code uses the standard library only. JSON Schema validation needs
# `jsonschema` (CI/tests only, requirements-dev.txt): without it the schema
# step and schema tests are skipped with a message, unless REQUIRE_JSONSCHEMA=1
# (set in CI), which turns the skip into an error.

PYTHON ?= python3
NODE ?= node
REQUIRE_JSONSCHEMA ?=
export REQUIRE_JSONSCHEMA

# Python packages whose tests/ directory is run with unittest (if it exists).
PY_TEST_PACKAGES := importer radar

# Node 22 treats `node --test` arguments as files/globs, not directories,
# so a glob is used (see docs/DECISIONS.md).
JS_TEST_GLOB := web/tests/**/*.test.js

EIPA_OPERATORS := fixtures/eipa/real-sample/operator.json fixtures/eipa/synthetic/operator.json

.PHONY: test test-python test-js validate-data fixtures fixtures-check perf-fixtures

test: test-python test-js validate-data
	@echo "== make test: OK"

test-python:
	@set -e; for pkg in $(PY_TEST_PACKAGES); do \
	  if [ -d "$$pkg/tests" ]; then \
	    echo "== unittest: $$pkg/tests"; \
	    $(PYTHON) -m unittest discover -s "$$pkg/tests" -t . ; \
	  fi; \
	done

test-js:
	@echo "== node --test: $(JS_TEST_GLOB)"
	@$(NODE) --test '$(JS_TEST_GLOB)'

# WP1: JSON syntax, JSON Schema (data/, fixtures/site-data/, pricing-cases)
# and rules beyond the schema (importer/validate.py).
validate-data:
	@echo "== JSON syntax: data/*.json"
	@set -e; for f in $(wildcard data/*.json); do \
	  $(PYTHON) -m json.tool "$$f" > /dev/null || { echo "INVALID JSON: $$f" >&2; exit 1; }; \
	done
	@echo "== JSON Schema: tools/check_schemas.py"
	@$(PYTHON) tools/check_schemas.py $(if $(filter 1,$(REQUIRE_JSONSCHEMA)),--require)
	@echo "== rules: python3 -m importer.validate data/"
	@$(PYTHON) -m importer.validate data/ --site-data fixtures/site-data \
	  --pricing-cases fixtures/pricing-cases.json $(foreach f,$(EIPA_OPERATORS),--operators $(f))

# Regenerate fixtures/eipa/synthetic/*.json and fixtures/site-data/*.json
# (needed after changing data/networks.json or data/adhoc_interpretation.json).
fixtures:
	@$(PYTHON) fixtures/eipa/synthetic/generate.py

fixtures-check:
	@$(PYTHON) fixtures/eipa/synthetic/generate.py --check

# Large dataset for performance tests -> fixtures/eipa/perf/out/ (git-ignored).
perf-fixtures:
	@$(PYTHON) fixtures/eipa/perf/generate.py

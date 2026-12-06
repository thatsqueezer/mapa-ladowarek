# Single entry point for all checks: `make test` (docs/PLAN.md §3, §6 WP0).
# Standard library only; nothing is installed.

PYTHON ?= python3
NODE ?= node

# Python packages whose tests/ directory is run with unittest (if it exists).
PY_TEST_PACKAGES := importer radar

# Node 22 treats `node --test` arguments as files/globs, not directories,
# so a glob is used (see docs/DECISIONS.md).
JS_TEST_GLOB := web/tests/**/*.test.js

.PHONY: test test-python test-js validate-data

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

# WP0: syntax check only. Full JSON Schema + rule validation arrives in WP1.
validate-data:
	@echo "== JSON syntax: data/*.json"
	@set -e; files="$(wildcard data/*.json)"; \
	if [ -z "$$files" ]; then echo "no data/*.json files yet (created in WP1)"; fi; \
	for f in $$files; do \
	  $(PYTHON) -m json.tool "$$f" > /dev/null || { echo "INVALID JSON: $$f" >&2; exit 1; }; \
	  echo "ok $$f"; \
	done

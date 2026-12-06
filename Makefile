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

# WP5: local site (layout described in web/README.md, built the same way by WP6).
SITE ?= site
SITE_FIXTURES ?= fixtures/eipa/synthetic
PORT ?= 8000
# Development files in web/ that are not published (D-011, D-035).
SITE_EXCLUDE := tests package.json README.md

.PHONY: test test-python test-js validate-data fixtures fixtures-check perf-fixtures perf import-sample site site-perf serve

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
# (needed after changing data/networks.json, data/adhoc_interpretation.json
# or the importer: site-data is the importer output for the synthetic EIPA files).
fixtures:
	@$(PYTHON) fixtures/eipa/synthetic/generate.py

fixtures-check:
	@$(PYTHON) fixtures/eipa/synthetic/generate.py --check

# Large dataset for performance tests -> fixtures/eipa/perf/out/ (git-ignored).
perf-fixtures:
	@$(PYTHON) fixtures/eipa/perf/generate.py

# WP2: importer on the perf dataset (time + output sizes) -> fixtures/eipa/perf/out/site-data/
# (git-ignored; also the `perf` data set for the frontend, WP5).
perf: perf-fixtures
	@$(PYTHON) -m importer.main --fixtures fixtures/eipa/perf/out --out fixtures/eipa/perf/out/site-data
	@ls -l fixtures/eipa/perf/out/site-data/*.json

# WP2: importer on the real EIPA sample -> /tmp/mapa-ladowarek-real-sample (+ schema check).
import-sample:
	@$(PYTHON) -m importer.main --fixtures fixtures/eipa/real-sample --out /tmp/mapa-ladowarek-real-sample
	@$(PYTHON) tools/check_schemas.py --site-data /tmp/mapa-ladowarek-real-sample $(if $(filter 1,$(REQUIRE_JSONSCHEMA)),--require)

# WP5: assemble $(SITE)/ = web/ (without dev files) + data/*.json (manual) + importer
# output for $(SITE_FIXTURES) in $(SITE)/data/. Real data: WP6 runs the importer
# without --fixtures. Example: make site SITE_FIXTURES=fixtures/eipa/real-sample
site:
	@case "$(SITE)" in ''|/|.|..) echo "refusing SITE=$(SITE)" >&2; exit 2;; esac
	@rm -rf "$(SITE)"
	@mkdir -p "$(SITE)/data"
	@cp -R web/. "$(SITE)/"
	@cd "$(SITE)" && rm -rf $(SITE_EXCLUDE)
	@cp data/tariffs.json data/networks.json data/adhoc_interpretation.json "$(SITE)/data/"
	@$(PYTHON) -m importer.main --fixtures "$(SITE_FIXTURES)" --out "$(SITE)/data"
	@echo "== site: $(SITE)/ (dane: $(SITE_FIXTURES)); podgląd: make serve"

# WP5: site on the large perf dataset (~6 100 locations / ~15 000 points).
site-perf: perf-fixtures
	@$(MAKE) --no-print-directory site SITE_FIXTURES=fixtures/eipa/perf/out

# WP5: local preview on http://127.0.0.1:$(PORT)/ (localhost = secure context, geolocation works).
serve:
	@test -f "$(SITE)/index.html" || { echo "brak $(SITE)/index.html — najpierw make site" >&2; exit 2; }
	@$(PYTHON) -m http.server --bind 127.0.0.1 --directory "$(SITE)" $(PORT)

"""Shared helpers for WP1 tests (paths, optional jsonschema, invalid-case patches)."""

import copy
import json
import os
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA = os.path.join(REPO, "data")
SITE = os.path.join(REPO, "fixtures", "site-data")
SYNTHETIC = os.path.join(REPO, "fixtures", "eipa", "synthetic")
REAL = os.path.join(REPO, "fixtures", "eipa", "real-sample")
PRICING_CASES = os.path.join(REPO, "fixtures", "pricing-cases.json")
INVALID = os.path.join(os.path.dirname(__file__), "invalid")

# CI sets REQUIRE_JSONSCHEMA=1: a missing jsonschema must fail there, not skip.
REQUIRE_JSONSCHEMA = os.environ.get("REQUIRE_JSONSCHEMA") == "1"
SKIP_MESSAGE = ("jsonschema nie jest zainstalowane — testy JSON Schema pominięte lokalnie "
                "(CI instaluje je z requirements-dev.txt)")


def load(path):
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def jsonschema_validators():
    """Return {schema name: validator} or skip the test (fail in CI)."""
    try:
        from tools.check_schemas import load_validators
        return load_validators()
    except ImportError:
        if REQUIRE_JSONSCHEMA:
            raise AssertionError("REQUIRE_JSONSCHEMA=1, a jsonschema nie jest zainstalowane")
        raise unittest.SkipTest(SKIP_MESSAGE)


def _resolve(node, key):
    if isinstance(key, dict):
        for item in node:
            if item.get("id") == key["id"]:
                return item
        raise KeyError(f"brak elementu o id={key['id']}")
    return node[key]


def _get(doc, path):
    node = doc
    for key in path:
        node = _resolve(node, key)
    return node


def apply_ops(doc, ops):
    doc = copy.deepcopy(doc)
    for op in ops:
        path = op["path"]
        value = copy.deepcopy(_get(doc, op["value_from"])) if "value_from" in op else copy.deepcopy(op.get("value"))
        if op["op"] == "append":
            _get(doc, path).append(value)
            continue
        parent = _get(doc, path[:-1])
        last = path[-1]
        if isinstance(last, dict):
            last = parent.index(_resolve(parent, last))
        if op["op"] == "set":
            parent[last] = value
        elif op["op"] == "remove":
            del parent[last]
        else:
            raise ValueError(op["op"])
    return doc


def invalid_cases():
    out = []
    for name in sorted(os.listdir(INVALID)):
        if name.endswith(".json"):
            for case in load(os.path.join(INVALID, name)):
                case["file"] = name
                out.append(case)
    return out


def base_documents():
    """Bases for invalid cases: frozen shared data from pricing-cases + site-data fixtures."""
    shared = load(PRICING_CASES)["shared"]
    return {
        "networks": {"networks": shared["networks"]},
        "interpretation": shared["interpretation"],
        "tariffs": {"tariffs": shared["tariffs"]},
        "stations": load(os.path.join(SITE, "stations.json")),
        "dynamic": load(os.path.join(SITE, "dynamic.json")),
        "quality": load(os.path.join(SITE, "quality.json")),
    }

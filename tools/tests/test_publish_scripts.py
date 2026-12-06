"""Tests of the publication scripts used by .github/workflows/publish.yml and keepalive.yml (WP6).

Offline: the importer runs on fixtures, the site download and `gh` are replaced by fakes.
"""

import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
import urllib.error
from unittest import mock

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(REPO, "tools"))

import check_freshness  # noqa: E402
import fetch_previous  # noqa: E402
import gh_issue  # noqa: E402
import publish_report  # noqa: E402

SYNTHETIC = os.path.join(REPO, "fixtures", "eipa", "synthetic")
REAL = os.path.join(REPO, "fixtures", "eipa", "real-sample")
REQUIRE = os.environ.get("REQUIRE_JSONSCHEMA") == "1"
SECRET = "0123456789abcdef0123456789abcdef"  # fake key: must never appear in any output


def run(cmd, env=None, cwd=REPO):
    full_env = dict(os.environ)
    full_env.pop("GITHUB_OUTPUT", None)
    full_env.pop("GITHUB_STEP_SUMMARY", None)
    full_env.update(env or {})
    return subprocess.run(cmd, cwd=cwd, env=full_env, text=True, capture_output=True, check=False)


def read_text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def load_json(path):
    return json.loads(read_text(path))


def read_outputs(path):
    """Parse a GITHUB_OUTPUT file (key=value and key<<DELIM … DELIM)."""
    out, lines, i = {}, read_text(path).split("\n"), 0
    while i < len(lines):
        line = lines[i]
        if "<<" in line and "=" not in line.split("<<")[0]:
            key, delim = line.split("<<", 1)
            j = lines.index(delim, i + 1)
            out[key] = "\n".join(lines[i + 1:j]) + "\n"
            i = j + 1
            continue
        if "=" in line:
            key, value = line.split("=", 1)
            out[key] = value
        i += 1
    return out


def write_executable(path, source):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(f"#!{sys.executable}\n" + textwrap.dedent(source))
    os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wp6-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)


class BuildSiteTest(TempDirTest):
    """tools/build_site.sh + importer on fixtures + full validation = the publish build on fixtures."""

    def test_site_on_fixtures_passes_schemas_and_rules(self):
        site = os.path.join(self.tmp, "site")
        result = run(["tools/build_site.sh", site])
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in ("index.html", "app.js", "config.js", "pricing.js", "style.css", "ui", "vendor"):
            self.assertTrue(os.path.exists(os.path.join(site, name)), name)
        for name in ("tests", "package.json", "README.md"):
            self.assertFalse(os.path.exists(os.path.join(site, name)), f"plik deweloperski {name} w site/")
        self.assertEqual(sorted(os.listdir(os.path.join(site, "data"))),
                         ["adhoc_interpretation.json", "networks.json", "tariffs.json"])

        data = os.path.join(site, "data")
        result = run([sys.executable, "-m", "importer.main", "--fixtures", SYNTHETIC, "--out", data])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(os.listdir(data)), sorted([
            "adhoc_interpretation.json", "networks.json", "tariffs.json", "stations.json", "dynamic.json",
            "meta.json", "network_stats.json", "quality.json"]))

        result = run([sys.executable, "-m", "importer.validate", "data/", "--site-data", data])
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = run([sys.executable, "tools/check_schemas.py", "--require", "--site-data", data])
        if result.returncode == 2 and not REQUIRE:
            self.skipTest("jsonschema nie jest zainstalowane — check_schemas.py pominięte lokalnie")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("błędy: 0", result.stdout)

    def test_refuses_dangerous_targets(self):
        for target in ("", "/", ".", "..", REPO):
            result = run(["tools/build_site.sh", target] if target else ["bash", "-c", "tools/build_site.sh ''"])
            self.assertEqual(result.returncode, 2, f"{target!r}: {result.stderr}")
        self.assertTrue(os.path.isfile(os.path.join(REPO, "Makefile")))


FAKE_IMPORTER = """
import json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_ARGS_LOG"], "w") as handle:
    json.dump({"args": args, "has_key": bool(os.environ.get("EIPA_HASH"))}, handle)
out = args[args.index("--out") + 1]
kind = os.environ.get("FAKE_QUALITY", "none")
if kind != "none":
    ok = kind == "ok"
    with open(os.path.join(out, "quality.json"), "w") as handle:
        json.dump({"ok": ok, "force_publish": kind == "forced",
                   "blockers": [] if ok else [{"code": "features_drop", "message": "spadek"}]}, handle)
sys.exit(int(os.environ.get("FAKE_CODE", "0")))
"""


class PublishImportTest(TempDirTest):
    """tools/publish_import.sh: exit codes 0/1/2/3/4 -> status, mode selection, flags."""

    def setUp(self):
        super().setUp()
        self.fake = os.path.join(self.tmp, "fake_importer.py")
        write_executable(self.fake, FAKE_IMPORTER)
        self.out = os.path.join(self.tmp, "site", "data")
        self.previous = os.path.join(self.tmp, "previous")
        os.makedirs(self.previous)
        self.args_log = os.path.join(self.tmp, "args.json")

    def invoke(self, code=0, quality="none", **env):
        output = os.path.join(self.tmp, "github_output")
        if os.path.exists(output):
            os.unlink(output)
        base = {"IMPORTER": self.fake, "OUT": self.out, "PREVIOUS_DIR": self.previous,
                "FAKE_ARGS_LOG": self.args_log, "FAKE_CODE": str(code), "FAKE_QUALITY": quality,
                "EIPA_HASH": SECRET, "GITHUB_OUTPUT": output}
        base.update(env)
        result = run(["tools/publish_import.sh"], env=base)
        self.assertNotIn(SECRET, result.stdout + result.stderr)
        outputs = read_outputs(output) if os.path.exists(output) else {}
        args = load_json(self.args_log) if os.path.exists(self.args_log) else None
        return result, outputs, args

    def test_exit_codes_map_to_status(self):
        cases = [
            (0, "ok", 0, "ok"),
            (0, "forced", 0, "forced"),
            (1, "blocked", 1, "blocked"),
            (1, "none", 1, "crash"),
            (2, "none", 2, "usage"),
            (3, "none", 3, "download"),
            (4, "none", 4, "rate_limit"),
            (7, "none", 7, "crash"),
        ]
        for code, quality, expected_code, status in cases:
            with self.subTest(code=code, quality=quality):
                result, outputs, args = self.invoke(code, quality)
                self.assertEqual(result.returncode, expected_code, result.stdout + result.stderr)
                self.assertEqual(outputs["code"], str(code))
                self.assertEqual(outputs["status"], status)
                self.assertEqual(outputs["mode"], "all")
                self.assertTrue(args["has_key"], "importer nie dostał EIPA_HASH")
                if code:
                    self.assertIn("::error::", result.stdout)
        result, _, _ = self.invoke(4)
        self.assertIn("nie uruchamiać ponownie w tej godzinie", result.stdout)

    def test_default_arguments_and_force_publish(self):
        _, _, args = self.invoke(0, "ok")
        self.assertEqual(args["args"], ["--out", self.out, "--previous-dir", self.previous, "--all"])
        for value in ("true", "1"):
            _, _, args = self.invoke(0, "forced", FORCE_PUBLISH=value)
            self.assertEqual(args["args"][-1], "--force-publish")
        _, _, args = self.invoke(0, "ok", FORCE_PUBLISH="false")
        self.assertNotIn("--force-publish", args["args"])

    def test_stale_quality_from_previous_run_is_removed(self):
        os.makedirs(self.out)
        with open(os.path.join(self.out, "quality.json"), "w") as handle:
            handle.write("{}")
        result, outputs, _ = self.invoke(1, "none")
        self.assertEqual(outputs["status"], "crash")

    def write_previous(self, generated_at):
        with open(os.path.join(self.previous, "stations.json"), "w") as handle:
            json.dump({"type": "FeatureCollection", "features": []}, handle)
        with open(os.path.join(self.previous, "meta.json"), "w") as handle:
            json.dump({"stations_generated_at": generated_at}, handle)

    def test_dynamic_mode(self):
        # No previous stations.json -> full import.
        _, outputs, args = self.invoke(0, "ok", IMPORT_MODE="dynamic")
        self.assertEqual(outputs["mode"], "all")
        self.assertIn("--all", args["args"])
        # Stale stations (> 24 h) -> full import.
        self.write_previous("2020-01-01T00:00:00Z")
        _, outputs, args = self.invoke(0, "ok", IMPORT_MODE="dynamic")
        self.assertEqual(outputs["mode"], "all")
        # Fresh stations -> --only dynamic.
        import datetime as dt
        now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.write_previous(now)
        _, outputs, args = self.invoke(0, "ok", IMPORT_MODE="dynamic")
        self.assertEqual(outputs["mode"], "dynamic")
        self.assertEqual(args["args"][-2:], ["--only", "dynamic"])
        self.assertNotIn("--all", args["args"])

    def test_unknown_mode(self):
        result, outputs, args = self.invoke(0, "ok", IMPORT_MODE="static")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(outputs["status"], "usage")
        self.assertIsNone(args)

    def test_real_importer_on_fixtures_ok_then_blocked(self):
        importer = f"{sys.executable} -m importer.main --fixtures"
        # First publication: empty previous/ -> ok (warning no_previous).
        result, outputs, _ = self.invoke(IMPORTER=f"{importer} {REAL}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs["status"], "ok")
        self.assertEqual(len(os.listdir(self.out)), 5)
        # Next run on a much smaller data set, previous = the first output -> features_drop block.
        shutil.rmtree(self.previous)
        shutil.copytree(self.out, self.previous)
        shutil.rmtree(self.out)
        result, outputs, _ = self.invoke(IMPORTER=f"{importer} {SYNTHETIC}")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(outputs["status"], "blocked")
        self.assertEqual(os.listdir(self.out), ["quality.json"])
        quality = load_json(os.path.join(self.out, "quality.json"))
        self.assertEqual([b["code"] for b in quality["blockers"]], ["features_drop"])
        # force_publish -> everything written, status forced.
        result, outputs, _ = self.invoke(IMPORTER=f"{importer} {SYNTHETIC}", FORCE_PUBLISH="true")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs["status"], "forced")
        self.assertEqual(len(os.listdir(self.out)), 5)


class FetchPreviousTest(TempDirTest):
    def test_pages_url(self):
        self.assertEqual(fetch_previous.pages_base_url("ThatSqueezer/mapa-ladowarek"),
                         "https://thatsqueezer.github.io/mapa-ladowarek/")
        self.assertEqual(fetch_previous.pages_base_url("Owner/owner.github.io"), "https://owner.github.io/")
        for bad in ("", "owner", "a/b/c", "/repo"):
            with self.assertRaises(ValueError):
                fetch_previous.pages_base_url(bad)
        self.assertEqual(fetch_previous.data_url("https://example.org/mapa"), "https://example.org/mapa/data/")
        with self.assertRaises(ValueError):
            fetch_previous.data_url("http://example.org/")

    def fake_get(self, responses, calls):
        def _get(url, timeout):
            calls.append(url)
            value = responses[url.rsplit("/", 1)[1]]
            if isinstance(value, list):
                value = value.pop(0)
            if isinstance(value, int):
                raise urllib.error.HTTPError(url, value, "error", {}, io.BytesIO(b""))
            if isinstance(value, Exception):
                raise value
            return value
        return _get

    def fetch(self, responses, files=fetch_previous.DEFAULT_FILES):
        calls = []
        with mock.patch.object(fetch_previous, "_get", self.fake_get(responses, calls)):
            result = fetch_previous.fetch_previous("https://o.github.io/r/", self.tmp, files,
                                                   delays=(0, 0), sleep=lambda s: None)
        return result, calls

    def test_first_publication_everything_404(self):
        (saved, missing), calls = self.fetch({name: 404 for name in fetch_previous.DEFAULT_FILES})
        self.assertEqual(saved, [])
        self.assertEqual(missing, list(fetch_previous.DEFAULT_FILES))
        self.assertEqual(calls[0], "https://o.github.io/r/data/stations.json")
        self.assertEqual(os.listdir(self.tmp), [])

    def test_saves_files_and_retries_5xx(self):
        responses = {"stations.json": [503, b'{"features": []}'], "dynamic.json": b"{}",
                     "meta.json": [urllib.error.URLError("timeout"), b"{}"], "quality.json": 404}
        (saved, missing), calls = self.fetch(responses)
        self.assertEqual(saved, ["stations.json", "dynamic.json", "meta.json"])
        self.assertEqual(missing, ["quality.json"])
        self.assertEqual(len(calls), 6)
        self.assertEqual(load_json(os.path.join(self.tmp, "stations.json")), {"features": []})

    def test_errors(self):
        for responses in ({"meta.json": [500, 500, 500]}, {"meta.json": 403}, {"meta.json": b"<html>"},
                          {"meta.json": [OSError("reset"), OSError("reset"), OSError("reset")]}):
            with self.subTest(responses=responses), self.assertRaises(fetch_previous.FetchError):
                self.fetch(responses, files=["meta.json"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "meta.json")))

    def test_cli_usage_error(self):
        result = run([sys.executable, "tools/fetch_previous.py", "--repo", "bad", "--out", self.tmp])
        self.assertEqual(result.returncode, 2)
        result = run([sys.executable, "tools/fetch_previous.py", "--base-url", "http://x.org/", "--out", self.tmp])
        self.assertEqual(result.returncode, 2)


class CheckFreshnessTest(TempDirTest):
    def meta(self, content):
        path = os.path.join(self.tmp, "meta.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content if isinstance(content, str) else json.dumps(content))
        return path

    def check(self, path, now, hours="48", field=None):
        output = os.path.join(self.tmp, "out")
        if os.path.exists(output):
            os.unlink(output)
        args = [path, "--max-age-hours", hours, "--now", now] + (["--field", field] if field else [])
        with mock.patch.dict(os.environ, {"GITHUB_OUTPUT": output}), \
             mock.patch("sys.stdout", new_callable=io.StringIO):
            code = check_freshness.main(args)
        return code, read_outputs(output)

    def test_fresh_stale_unknown(self):
        path = self.meta({"stations_generated_at": "2026-12-04T02:20:00Z", "dynamic_generated_at": "2026-12-06T02:20:00Z"})
        code, out = self.check(path, "2026-12-06T02:20:00Z")
        self.assertEqual((code, out["fresh"], out["age_hours"]), (0, "true", "48.0"))
        code, out = self.check(path, "2026-12-06T02:21:00Z")
        self.assertEqual((code, out["fresh"]), (1, "false"))
        self.assertEqual(out["generated_at"], "2026-12-04T02:20:00Z")
        code, _ = self.check(path, "2026-12-06T02:21:00Z", hours="1", field="dynamic_generated_at")
        self.assertEqual(code, 0)
        code, out = self.check(os.path.join(self.tmp, "missing.json"), "2026-12-06T00:00:00Z")
        self.assertEqual((code, out["fresh"]), (2, "unknown"))
        for bad in ("not json", {"stations_generated_at": "2026-12-04 02:20"}, {}, []):
            code, _ = self.check(self.meta(bad), "2026-12-06T00:00:00Z")
            self.assertEqual(code, 2, bad)


QUALITY_BLOCKED = {
    "generated_at": "2026-12-06T02:20:00Z", "ok": False, "force_publish": False,
    "counts": {"features": 30, "points": 45, "operators": 12, "operators_mapped": 3},
    "shares_pct": {"points_with_adhoc_price": 95.56, "points_with_status": 91.11, "points_mapped": 40.0},
    "suspect": {"locations": 2, "prices": 11},
    "previous": {"features": 48, "features_drop_pct": 37.5, "status_share_drop_pp": 8.89},
    "blockers": [{"code": "features_drop", "message": "Liczba lokalizacji spadła o 37.5% (48 → 30); ```x``` @user"}],
    "warnings": [{"code": "suspended_stations", "message": "operator <img src=x>"}],
}


class PublishReportTest(TempDirTest):
    RUN = "https://github.com/o/r/actions/runs/1"
    ALL_OK = [("site", "success"), ("previous", "success"), ("import", "success"), ("deps", "success"),
              ("schemas", "success"), ("upload", "success")]

    def test_success(self):
        ok, stage, report = publish_report.build_report(self.ALL_OK, None, "ok", "0", "all", self.RUN)
        self.assertTrue(ok)
        self.assertIsNone(stage)
        self.assertIn(self.RUN, report)

    def test_blocked(self):
        steps = [("site", "success"), ("previous", "success"), ("import", "failure"), ("deps", "skipped"),
                 ("schemas", "skipped"), ("upload", "skipped")]
        ok, stage, report = publish_report.build_report(steps, QUALITY_BLOCKED, "blocked", "1", "all", self.RUN)
        self.assertFalse(ok)
        self.assertEqual(stage, "import")
        self.assertIn("Blokada jakości (kod 1)", report)
        self.assertIn("force_publish", report)
        self.assertIn("lokalizacje: 30, punkty: 45", report)
        self.assertIn("`ok`: false, `force_publish`: false", report)
        self.assertIn("spadek 37.5%", report)
        # Blocker text quoted in a code block that it cannot break out of; warnings by code only.
        block = report.split("```text\n", 1)[1].split("\n```", 1)[0]
        self.assertIn("features_drop: Liczba lokalizacji spadła o 37.5%", block)
        self.assertNotIn("```", block)
        self.assertIn("`suspended_stations`", report)
        self.assertNotIn("<img", report)

    def test_rate_limit_and_other_stages(self):
        steps = [("site", "success"), ("previous", "success"), ("import", "failure")]
        _, _, report = publish_report.build_report(steps, None, "rate_limit", "4", "all", self.RUN)
        self.assertIn("Nie uruchamiaj importu ponownie w tej godzinie", report)
        self.assertIn("Brak `quality.json`", report)
        _, stage, report = publish_report.build_report([("site", "success"), ("previous", "failure")],
                                                       None, "", "", "", self.RUN)
        self.assertEqual(stage, "previous")
        self.assertIn("nie został uruchomiony", report)
        steps = self.ALL_OK[:4] + [("schemas", "failure"), ("upload", "skipped")]
        _, stage, report = publish_report.build_report(steps, QUALITY_BLOCKED, "forced", "0", "all", self.RUN)
        self.assertEqual(stage, "schemas")
        self.assertIn("pełnej walidacji JSON Schema", report)

    def test_cli_writes_outputs(self):
        quality = os.path.join(self.tmp, "quality.json")
        with open(quality, "w", encoding="utf-8") as handle:
            json.dump(QUALITY_BLOCKED, handle)
        output, summary = os.path.join(self.tmp, "out"), os.path.join(self.tmp, "summary")
        result = run([sys.executable, "tools/publish_report.py", "--quality", quality,
                      "--step", "site=success", "--step", "previous=success", "--step", "import=failure",
                      "--step", "deps=skipped", "--import-status", "blocked", "--import-code", "1",
                      "--run-url", self.RUN], env={"GITHUB_OUTPUT": output, "GITHUB_STEP_SUMMARY": summary})
        self.assertEqual(result.returncode, 0, result.stderr)
        outputs = read_outputs(output)
        self.assertEqual(outputs["ok"], "false")
        self.assertEqual(outputs["stage"], "import")
        self.assertIn("Blokada jakości", outputs["report"])
        self.assertEqual(read_text(summary), outputs["report"])


FAKE_GH = """
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a") as handle:
    handle.write(json.dumps(sys.argv[1:]) + "\\n")
if sys.argv[1:3] == ["issue", "list"]:
    print(os.environ.get("FAKE_GH_ISSUES", "[]"))
sys.exit(int(os.environ.get("FAKE_GH_EXIT", "0")) if sys.argv[1:3] != ["issue", "list"] else 0)
"""


class GhIssueTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.gh = os.path.join(self.tmp, "gh")
        write_executable(self.gh, FAKE_GH)
        self.log = os.path.join(self.tmp, "gh.log")
        self.body = os.path.join(self.tmp, "body.md")
        with open(self.body, "w", encoding="utf-8") as handle:
            handle.write("raport\n")

    def call(self, action, issues, exit_code=0):
        if os.path.exists(self.log):
            os.unlink(self.log)
        result = run([sys.executable, "tools/gh_issue.py", action, "--title", "Import nieudany",
                      "--label", "import", "--body-file", self.body],
                     env={"GH_BIN": self.gh, "FAKE_GH_LOG": self.log, "FAKE_GH_ISSUES": json.dumps(issues),
                          "FAKE_GH_EXIT": str(exit_code)})
        calls = [json.loads(line) for line in read_text(self.log).splitlines()] if os.path.exists(self.log) else []
        return result, calls

    def test_open_creates_label_and_issue_when_none(self):
        result, calls = self.call("open", [{"number": 3, "title": "Nieświeże dane na stronie"}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[0][:2], ["issue", "list"])
        self.assertIn("--label", calls[0])
        self.assertEqual(calls[1][:4], ["label", "create", "import", "--force"])
        self.assertEqual(calls[2], ["issue", "create", "--title", "Import nieudany", "--label", "import",
                                    "--body-file", self.body])
        self.assertEqual(len(calls), 3)

    def test_open_comments_on_existing_issue(self):
        issues = [{"number": 9, "title": "Import nieudany"}, {"number": 4, "title": "Import nieudany"},
                  {"number": 5, "title": "Import nieudany (stary)"}]
        result, calls = self.call("open", issues)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[1:], [["issue", "comment", "4", "--body-file", self.body]])

    def test_close(self):
        result, calls = self.call("close", [{"number": 4, "title": "Import nieudany"}])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[1:], [["issue", "comment", "4", "--body-file", self.body],
                                     ["issue", "close", "4", "--reason", "completed"]])
        result, calls = self.call("close", [])
        self.assertEqual(len(calls), 1)

    def test_gh_failure(self):
        result, _ = self.call("open", [], exit_code=1)
        self.assertEqual(result.returncode, 1)
        self.assertIn("BŁĄD", result.stderr)


if __name__ == "__main__":
    unittest.main()

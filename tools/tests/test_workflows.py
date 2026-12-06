"""Static checks of .github/workflows/*.yml (WP6; GitHub Actions cannot run locally).

- every workflow is valid YAML (PyYAML from requirements-dev.txt);
- every `uses:` is pinned to a full 40-character commit SHA with a version comment,
  and publish/keepalive use exactly the SHAs verified with `git ls-remote` (D-038);
- the EIPA secret appears only in the import step of publish.yml;
- permissions: none at workflow level, minimal per job;
- concurrency, triggers, WP6b disabled, no `${{ … }}` inside `run:` scripts.
"""

import os
import re
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
WORKFLOWS = os.path.join(REPO, ".github", "workflows")
REQUIRE = os.environ.get("REQUIRE_JSONSCHEMA") == "1"  # CI: all requirements-dev.txt tools required

# Verified 2026-12-06 with `git ls-remote https://github.com/actions/<repo>.git`
# (lightweight tags: tag SHA = commit SHA). Update together with docs/DECISIONS.md.
VERIFIED = {
    "actions/checkout": ("3d3c42e5aac5ba805825da76410c181273ba90b1", "v7.0.1"),
    "actions/setup-python": ("6d4fd22b20465ccc0f7354476588e8df7c9ca0e0", "v7.1.0"),
    "actions/upload-pages-artifact": ("fc324d3547104276b827a68afc52ff2a11cc49c9", "v5.0.0"),
    "actions/deploy-pages": ("368f82528645a54fb793d4d04e342629a3f51346", "v5.0.1"),
}

USES_RE = re.compile(r"^\s*(?:-\s+)?uses:\s*(\S+)\s*(#.*)?$")
PINNED_RE = re.compile(r"^([\w.-]+/[\w./-]+)@([0-9a-f]{40})$")
DAILY_CRON = "17 2 * * *"
WP6B_CRON = "7-59/15 * * * *"


def workflow_files():
    return sorted(f for f in os.listdir(WORKFLOWS) if f.endswith((".yml", ".yaml")))


def read(name):
    with open(os.path.join(WORKFLOWS, name), encoding="utf-8") as handle:
        return handle.read()


def load_yaml(name):
    try:
        import yaml  # noqa: PLC0415 — CI/test tool (requirements-dev.txt)
    except ImportError:
        if REQUIRE:
            raise AssertionError("REQUIRE_JSONSCHEMA=1, a PyYAML nie jest zainstalowane (requirements-dev.txt)")
        raise unittest.SkipTest("PyYAML nie jest zainstalowane — parsowanie workflowów pominięte lokalnie")
    return yaml.safe_load(read(name))


def triggers(workflow):
    # YAML 1.1: the key `on` is parsed as boolean True.
    return workflow.get("on", workflow.get(True))


def steps_by_id(job):
    return {step.get("id"): step for step in job.get("steps", []) if step.get("id")}


def all_run_scripts(workflow):
    for job_name, job in workflow["jobs"].items():
        for step in job.get("steps", []):
            if "run" in step:
                yield job_name, step.get("name", "?"), step["run"]


class PinnedActionsTest(unittest.TestCase):
    def test_every_uses_is_pinned_to_full_sha_with_version_comment(self):
        found = 0
        for name in workflow_files():
            for number, line in enumerate(read(name).splitlines(), 1):
                match = USES_RE.match(line)
                if not match:
                    continue
                found += 1
                ref, comment = match.group(1), match.group(2) or ""
                where = f"{name}:{number}: {line.strip()}"
                self.assertRegex(ref, PINNED_RE, f"akcja nieprzypięta do pełnego SHA — {where}")
                self.assertRegex(comment, r"^#\s*v\d+(\.\d+)*\s*$", f"brak komentarza z wersją — {where}")
        self.assertGreater(found, 0)

    def test_publish_and_keepalive_use_verified_shas(self):
        for name in ("publish.yml", "keepalive.yml"):
            for line in read(name).splitlines():
                match = USES_RE.match(line)
                if not match:
                    continue
                pinned = PINNED_RE.match(match.group(1))
                self.assertIsNotNone(pinned, f"{name}: {line.strip()}")
                action, sha = pinned.groups()
                self.assertIn(action, VERIFIED, f"{name}: akcja spoza listy zweryfikowanych: {action}")
                self.assertEqual(sha, VERIFIED[action][0], f"{name}: {action}")
                self.assertIn(VERIFIED[action][1], match.group(2), f"{name}: {action} — komentarz wersji")

    def test_no_local_or_docker_actions(self):
        for name in workflow_files():
            for line in read(name).splitlines():
                match = USES_RE.match(line)
                if match:
                    self.assertFalse(match.group(1).startswith(("./", "docker://")), f"{name}: {line.strip()}")


class WorkflowYamlTest(unittest.TestCase):
    def test_all_workflows_parse(self):
        for name in workflow_files():
            workflow = load_yaml(name)
            self.assertIsInstance(workflow, dict, name)
            self.assertIn("jobs", workflow, name)
            self.assertIsNotNone(triggers(workflow), name)

    def test_no_expressions_inside_run_scripts(self):
        # Values from contexts go through `env:` (no template injection, D-041).
        for name in ("publish.yml", "keepalive.yml"):
            for job, step, script in all_run_scripts(load_yaml(name)):
                self.assertNotIn("${{", script, f"{name}: job {job}, krok {step}")

    def test_jobs_have_timeouts_and_permissions(self):
        for name in ("publish.yml", "keepalive.yml"):
            workflow = load_yaml(name)
            self.assertEqual(workflow.get("permissions"), {}, f"{name}: permissions: {{}} na poziomie workflow")
            for job_name, job in workflow["jobs"].items():
                self.assertIn("timeout-minutes", job, f"{name}: {job_name}")
                self.assertIsInstance(job.get("permissions"), dict, f"{name}: {job_name} bez permissions")
                for scope, level in job["permissions"].items():
                    self.assertIn(level, ("read", "write", "none"), f"{name}: {job_name}.{scope}")


class PublishWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wf = load_yaml("publish.yml")
        cls.text = read("publish.yml")

    def test_triggers(self):
        on = triggers(self.wf)
        self.assertEqual([entry["cron"] for entry in on["schedule"]], [DAILY_CRON])
        inputs = on["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["force_publish"]["type"], "boolean")
        self.assertIs(inputs["force_publish"]["default"], False)
        self.assertEqual(inputs["mode"]["options"], ["all", "dynamic"])
        self.assertEqual(inputs["mode"]["default"], "all")

    def test_wp6b_schedule_prepared_but_disabled(self):
        self.assertIn(f'# - cron: "{WP6B_CRON}"', self.text)
        self.assertNotIn(WP6B_CRON, [entry["cron"] for entry in triggers(self.wf)["schedule"]])

    def test_import_mode_expression_matches_daily_cron(self):
        mode = steps_by_id(self.wf["jobs"]["build"])["import"]["env"]["IMPORT_MODE"]
        self.assertIn(f"github.event.schedule != '{DAILY_CRON}'", mode)
        self.assertIn("inputs.mode", mode)

    def test_concurrency_shared_with_eipa_snapshot(self):
        concurrency = self.wf["concurrency"]
        self.assertEqual(concurrency, {"group": "eipa-download", "cancel-in-progress": False, "queue": "max"})
        snapshot = load_yaml("eipa-snapshot.yml")["concurrency"]
        self.assertEqual(snapshot["group"], concurrency["group"])
        self.assertIs(snapshot["cancel-in-progress"], False)

    def test_permissions_per_job(self):
        jobs = self.wf["jobs"]
        self.assertEqual(jobs["build"]["permissions"], {"contents": "read"})
        self.assertEqual(jobs["deploy"]["permissions"], {"pages": "write", "id-token": "write"})
        self.assertEqual(jobs["issue"]["permissions"], {"contents": "read", "issues": "write"})

    def test_secret_only_in_import_step(self):
        self.assertNotIn("env", self.wf, "env na poziomie workflow")
        occurrences = [line for line in self.text.splitlines() if "secrets." in line]
        self.assertEqual(occurrences, ["          EIPA_HASH: ${{ secrets.EIPA_HASH }}"])
        for job_name, job in self.wf["jobs"].items():
            self.assertNotIn("EIPA_HASH", str(job.get("env", {})), job_name)
            for step in job.get("steps", []):
                text = str(step)
                if job_name == "build" and step.get("id") == "import":
                    self.assertEqual(step["env"]["EIPA_HASH"], "${{ secrets.EIPA_HASH }}")
                    self.assertEqual(step["run"].strip(), "tools/publish_import.sh")
                else:
                    self.assertNotIn("EIPA_HASH", text, f"{job_name}: {step.get('name')}")
                    self.assertNotIn("secrets.", text, f"{job_name}: {step.get('name')}")

    def test_build_steps_order(self):
        steps = self.wf["jobs"]["build"]["steps"]
        ids = [step.get("id") for step in steps]
        self.assertEqual(ids, [None, None, "site", "previous", "import", "deps", "schemas", "upload", "report"])
        self.assertIs(steps[0]["with"]["persist-credentials"], False)
        self.assertEqual(steps[1]["with"]["python-version"], "3.12")
        by_id = steps_by_id(self.wf["jobs"]["build"])
        self.assertIn("tools/build_site.sh site", by_id["site"]["run"])
        self.assertIn("tools/fetch_previous.py", by_id["previous"]["run"])
        self.assertIn("--out previous", by_id["previous"]["run"])
        self.assertEqual(by_id["import"]["env"]["OUT"], "site/data")
        self.assertEqual(by_id["import"]["env"]["PREVIOUS_DIR"], "previous")
        self.assertIn("requirements-dev.txt", by_id["deps"]["run"])
        self.assertIn("--no-deps", by_id["deps"]["run"])
        self.assertIn("tools/check_schemas.py --require --site-data site/data", by_id["schemas"]["run"])
        self.assertIn("importer.validate data/ --site-data site/data", by_id["schemas"]["run"])
        self.assertEqual(by_id["upload"]["with"]["path"], "site/")
        self.assertEqual(by_id["report"]["if"], "${{ always() }}")
        for step_id in ("site", "previous", "import", "deps", "schemas", "upload"):
            self.assertIn(f"steps.{step_id}.outcome", str(by_id["report"]["env"]), step_id)

    def test_force_publish_passed_via_env(self):
        env = steps_by_id(self.wf["jobs"]["build"])["import"]["env"]
        self.assertEqual(env["FORCE_PUBLISH"], "${{ inputs.force_publish && 'true' || 'false' }}")

    def test_deploy_job(self):
        deploy = self.wf["jobs"]["deploy"]
        self.assertEqual(deploy["needs"], "build")
        self.assertNotIn("if", deploy)  # runs only when build succeeded
        self.assertEqual(deploy["environment"]["name"], "github-pages")
        self.assertEqual([s["uses"].split("@")[0] for s in deploy["steps"]], ["actions/deploy-pages"])

    def test_issue_job(self):
        issue = self.wf["jobs"]["issue"]
        self.assertEqual(issue["needs"], ["build", "deploy"])
        self.assertEqual(issue["if"], "${{ !cancelled() }}")
        script = issue["steps"][-1]["run"]
        self.assertIn('tools/gh_issue.py close --title "Import nieudany" --label import', script)
        self.assertIn('tools/gh_issue.py open --title "Import nieudany" --label import', script)
        self.assertEqual(issue["steps"][-1]["env"]["GH_TOKEN"], "${{ github.token }}")

    def test_referenced_scripts_exist(self):
        for path in ("tools/build_site.sh", "tools/publish_import.sh"):
            full = os.path.join(REPO, path)
            self.assertTrue(os.path.isfile(full), path)
            self.assertTrue(os.access(full, os.X_OK), f"{path} nie jest wykonywalny")
        for path in ("tools/fetch_previous.py", "tools/publish_report.py", "tools/gh_issue.py",
                     "tools/check_schemas.py", "tools/check_freshness.py", "requirements-dev.txt"):
            self.assertTrue(os.path.isfile(os.path.join(REPO, path)), path)


class KeepaliveWorkflowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wf = load_yaml("keepalive.yml")

    def test_schedules_match_job_conditions(self):
        crons = [entry["cron"] for entry in triggers(self.wf)["schedule"]]
        self.assertEqual(len(crons), 2)
        daily, monthly = crons
        self.assertTrue(monthly.split()[2] == "1" and monthly.split()[3:] == ["*", "*"], monthly)
        self.assertIn(f"github.event.schedule == '{daily}'", self.wf["jobs"]["freshness"]["if"])
        self.assertIn(f"github.event.schedule == '{monthly}'", self.wf["jobs"]["keepalive"]["if"])
        self.assertIn("workflow_dispatch", triggers(self.wf))

    def test_keepalive_job(self):
        job = self.wf["jobs"]["keepalive"]
        self.assertEqual(job["permissions"], {"actions": "write"})
        script = job["steps"][0]["run"]
        self.assertIn('gh api -X PUT "repos/$GITHUB_REPOSITORY/actions/workflows/$workflow/enable"', script)
        self.assertIn("publish.yml", script)
        self.assertIn("keepalive.yml", script)

    def test_freshness_job(self):
        job = self.wf["jobs"]["freshness"]
        self.assertEqual(job["permissions"], {"contents": "read", "issues": "write"})
        script = "\n".join(step.get("run", "") for step in job["steps"])
        self.assertIn("--max-age-hours 48", script)
        self.assertIn("tools/gh_issue.py open", script)
        self.assertIn("tools/gh_issue.py close", script)
        self.assertNotIn("secrets.", read("keepalive.yml"))


if __name__ == "__main__":
    unittest.main()

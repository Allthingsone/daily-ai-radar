import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import yaml

from daily_radar.db import Database


ROOT = Path(__file__).resolve().parents[1]


class WorkflowScheduleTests(unittest.TestCase):
    def test_saved_state_report_preserves_the_ledger_and_never_calls_the_model(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            database.record_llm_usage({"purpose": "interrupted", "status": "failed",
                                       "total_tokens": 400, "estimated_cost_usd": 0.25})
            database.save_screening_checkpoint("saved", {"selected": False})
            before = database.path.read_bytes()
            result = subprocess.run([sys.executable, str(ROOT / ".github/scripts/radar-state.py")],
                check=True, capture_output=True, text=True,
                env={**os.environ, "DAILY_RADAR_DB": str(database.path), "DEEPSEEK_API_KEY": ""})
            report = json.loads(result.stdout)
            self.assertEqual(report["validated_checkpoints_all_dates"], 1)
            self.assertEqual(report["last_calls"][0]["total_tokens"], 400)
            self.assertEqual(report["last_calls"][0]["estimated_cost_usd"], 0.25)
            self.assertEqual(database.path.read_bytes(), before)

    def test_rolling_state_is_only_the_last_cache_fallback(self):
        workflow = yaml.load((ROOT / ".github/workflows/pages.yml").read_text(), Loader=yaml.BaseLoader)
        cache = next(step for step in workflow["jobs"]["build"]["steps"] if step.get("name") == "Restore same-day radar state")["with"]
        keys = cache["restore-keys"].strip().splitlines()
        self.assertEqual(keys[-1], "daily-radar-state-${{ runner.os }}-")
        self.assertIn("outputs.value", keys[0])
        self.assertIn("outputs.value", keys[1])
        self.assertIn("outputs.digest_date", keys[2])
        # Delivery and budget guards remain scoped to the requested day.
        for name in ("Restore today's successful-delivery marker", "Restore today's exhausted-budget marker"):
            guard = next(step for step in workflow["jobs"]["build"]["steps"] if step.get("name") == name)
            self.assertNotIn("restore-keys", guard["with"])

    def test_daily_schedule_has_overnight_news_and_five_publish_fallbacks(self):
        path = ROOT / ".github" / "workflows" / "pages.yml"
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)

        triggers = workflow["on"]
        schedules = triggers["schedule"]
        self.assertEqual(
            [entry["cron"] for entry in schedules],
            [
                "10 0 * * *",
                "50 0 * * *",
                "10 1 * * *",
                "30 1 * * *",
                "50 1 * * *",
                "10 2 * * *",
            ],
        )
        self.assertTrue(
            all(entry["timezone"] == "Asia/Shanghai" for entry in schedules)
        )
        self.assertIn("force", triggers["workflow_dispatch"]["inputs"])
        self.assertIn("phase", triggers["workflow_dispatch"]["inputs"])
        self.assertEqual(
            triggers["workflow_dispatch"]["inputs"]["phase"]["options"],
            ["publish", "news", "inspect"],
        )
        self.assertEqual(workflow["concurrency"]["cancel-in-progress"], "false")

        jobs = workflow["jobs"]
        phase = next(step for step in jobs["build"]["steps"] if step.get("id") == "execution-phase")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "phase"
            for requested, cron, expected in (("", "10 0 * * *", "news"), ("", "50 0 * * *", "publish"),
                                               ("publish", "10 0 * * *", "publish"), ("news", "", "news"),
                                               ("inspect", "", "inspect")):
                output.write_text("")
                subprocess.run(["bash", "-e", "-c", phase["run"]], check=True,
                    env={**os.environ, "REQUESTED_PHASE": requested, "SCHEDULE_EXPRESSION": cron,
                         "GITHUB_OUTPUT": str(output)}, capture_output=True)
                self.assertEqual(output.read_text(), f"value={expected}\n")
        self.assertIn("mark-success", jobs)
        self.assertIn("daily-radar-success-", path.read_text(encoding="utf-8"))
        self.assertIn("aliyun-fc/test/*.test.js", path.read_text(encoding="utf-8"))
        self.assertNotIn("cloudflare-worker", path.read_text(encoding="utf-8"))
        email_step = next(
            step
            for step in jobs["build"]["steps"]
            if step.get("name") == "Send daily email"
        )
        self.assertNotIn("continue-on-error", email_step)
        self.assertIn("exit 1", email_step["run"])

        news_step = next(
            step
            for step in jobs["build"]["steps"]
            if step.get("name") == "Pre-screen verified news"
        )
        publish_step = next(
            step
            for step in jobs["build"]["steps"]
            if step.get("name") == "Collect papers and finalize digest"
        )
        self.assertEqual(news_step["run"], "daily-radar collect --kind news")
        self.assertIn("daily-radar collect --kind publish", publish_step["run"])
        self.assertNotIn("daily-radar collect --kind all", publish_step["run"])
        self.assertIn("phase == 'publish'", jobs["deploy"]["if"])

    def test_extra_budget_is_opt_in_and_scoped_to_one_forced_manual_run(self):
        path = ROOT / ".github" / "workflows" / "pages.yml"
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        budget_input = workflow["on"]["workflow_dispatch"]["inputs"]["rerun_budget"]
        self.assertEqual(budget_input["type"], "boolean")
        self.assertEqual(budget_input["default"], "false")
        ceiling = workflow["on"]["workflow_dispatch"]["inputs"]["rerun_budget_ceiling"]
        self.assertEqual(ceiling["type"], "choice")
        self.assertEqual(ceiling["default"], "2")
        self.assertEqual(ceiling["options"], ["2", "3", "4"])
        steps = workflow["jobs"]["build"]["steps"]
        budget_step = next(
            step for step in steps
            if step.get("name") == "Apply approved one-run budget override"
        )
        for guard in (
            "steps.daily-guard.outputs.should_run == 'true'",
            "github.event_name == 'workflow_dispatch'",
            "inputs.force && inputs.rerun_budget",
        ):
            self.assertIn(guard, budget_step["if"])
        self.assertEqual(budget_step["env"]["RERUN_BUDGET_CEILING"], "${{ inputs.rerun_budget_ceiling || '2' }}")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "github-env"
            for requested in ("2", "3", "4", "5", "3; echo unsafe", ""):
                with self.subTest(requested=requested):
                    output.write_text("")
                    result = subprocess.run(
                        ["bash", "-e", "-c", budget_step["run"]],
                        env={**os.environ, "RERUN_BUDGET_CEILING": requested, "GITHUB_ENV": str(output)},
                        text=True, capture_output=True, check=False,
                    )
                    if requested in ("2", "3", "4"):
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(output.read_text(),
                            f"DAILY_RADAR_LLM_DAILY_TOKEN_LIMIT={requested}000000\n"
                            f"DAILY_RADAR_LLM_DAILY_COST_LIMIT_USD={requested}.00\n")
                    else:
                        self.assertNotEqual(result.returncode, 0)
                        self.assertEqual(output.read_text(), "")
        self.assertIn('>> "$GITHUB_ENV"', budget_step["run"])
        names = [step["name"] for step in steps]
        self.assertLess(names.index("Run offline tests"), names.index(budget_step["name"]))
        self.assertLess(
            names.index("Restore today's published DeepSeek usage"),
            names.index(budget_step["name"]),
        )
        self.assertLess(
            names.index(budget_step["name"]), names.index("Collect papers and finalize digest")
        )
        profile = workflow["on"]["workflow_dispatch"]["inputs"]["recovery_profile"]
        self.assertEqual(profile["default"], "none")
        self.assertEqual(profile["options"], ["none", "dec9-timeout"])
        recovery_step = next(step for step in steps if step["name"] == "Configure original December 9 recovery")
        self.assertIn("inputs.recovery_profile == 'dec9-timeout'", recovery_step["if"])
        self.assertLess(names.index(budget_step["name"]), names.index(recovery_step["name"]))
        self.assertLess(names.index(recovery_step["name"]), names.index("Collect papers and finalize digest"))
        defaults = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
        self.assertEqual(defaults["llm"]["daily_token_limit"], 1000000)
        self.assertEqual(defaults["llm"]["daily_cost_limit_usd"], 1.0)

    def test_budget_stop_is_saved_on_failure_and_scoped_to_billing_day(self):
        workflow = yaml.load((ROOT / ".github/workflows/pages.yml").read_text(), Loader=yaml.BaseLoader)
        steps = {step["name"]: step for step in workflow["jobs"]["build"]["steps"]}
        restore = steps["Restore today's exhausted-budget marker"]
        save = steps["Save exhausted-budget marker"]
        self.assertEqual(restore["with"]["key"], save["with"]["key"])
        self.assertIn("outputs.value", restore["with"]["key"])
        self.assertNotIn("digest_date", restore["with"]["key"])
        self.assertNotIn("restore-keys", restore["with"])
        for name in ("Record exhausted daily budget", "Save exhausted-budget marker"):
            self.assertIn("always()", steps[name]["if"])
            for phase in ("news", "papers"):
                self.assertIn(f"steps.collect-{phase}.outputs.budget_exhausted == 'true'", steps[name]["if"])
        guard = steps["Skip delivered digests and exhausted paper retries"]
        self.assertEqual(guard["env"]["BUDGET_STOP_CACHE_HIT"], "${{ steps.daily-budget-stop.outputs.cache-hit }}")
        self.assertEqual(steps["Pre-screen verified news"]["id"], "collect-news")
        self.assertEqual(steps["Collect papers and finalize digest"]["id"], "collect-papers")
        self.assertNotIn("continue-on-error", steps["Collect papers and finalize digest"])

    def test_dated_replay_keeps_billing_cache_and_delivery_dates_separate(self):
        path = ROOT / ".github" / "workflows" / "pages.yml"
        workflow = yaml.load(path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        self.assertIn("inputs.target_date", workflow["run-name"])
        self.assertIn(" · replay {0}", workflow["run-name"])
        self.assertEqual(workflow["on"]["workflow_dispatch"]["inputs"]["target_date"]["default"], "")
        build = workflow["jobs"]["build"]
        steps = {step["name"]: step for step in build["steps"]}
        self.assertIn("outputs.digest_date", build["outputs"]["local_date"])
        self.assertIn("outputs.digest_date", steps["Restore today's successful-delivery marker"]["with"]["key"])
        cache = steps["Restore same-day radar state"]["with"]
        self.assertIn("outputs.value", cache["key"])
        self.assertLess(cache["restore-keys"].index("outputs.value"), cache["restore-keys"].index("outputs.digest_date"))
        self.assertIn("outputs.value", steps["Save same-day radar state, including failed-call usage"]["with"]["key"])
        self.assertIn('collect --kind publish --date "$TARGET_DATE"', steps["Collect papers and finalize digest"]["run"])
        self.assertIn('--date "$TARGET_DATE"', steps["Build static site"]["run"])
        self.assertIn('--date "$TARGET_DATE"', steps["Send daily email"]["run"])
        self.assertIn("--include-root", steps["Preserve published historical archives"]["run"])
        date_script = steps["Compute Shanghai usage date"]["run"].split("\n", 1)[1].rsplit("\nPY", 1)[0]
        compile(date_script, "workflow date validation", "exec")
        self.assertIn("parsed >= today", date_script)
        self.assertIn('os.environ["FORCE_RUN"] != "true"', date_script)

    def test_aliyun_watchdog_uses_a_simple_interval_and_auto_phase(self):
        config_path = ROOT / "aliyun-fc" / "deployment-config.json"
        config = json.loads(config_path.read_text(encoding="utf-8"))

        self.assertEqual(
            [trigger["cron"] for trigger in config["triggers"]],
            ["@every 10m"],
        )
        self.assertEqual(
            [trigger["payload"] for trigger in config["triggers"]],
            ['{"phase":"auto"}'],
        )
        self.assertEqual(config["function"]["runtime"], "nodejs20")
        self.assertEqual(config["function"]["handler"], "index.handler")
        self.assertEqual(config["function"]["timeout_seconds"], 60)
        self.assertTrue(config["function"]["internet_access"])
        self.assertEqual(
            config["environment_values_except_token"]["GITHUB_REPO"],
            "daily-ai-radar",
        )
        self.assertIn(
            "GITHUB_ACTIONS_TOKEN", config["required_environment_variables"]
        )
        self.assertNotIn(
            "GITHUB_ACTIONS_TOKEN", config["environment_values_except_token"]
        )


if __name__ == "__main__":
    unittest.main()

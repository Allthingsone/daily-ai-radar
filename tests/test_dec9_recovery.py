import importlib.util
import os
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import yaml

from daily_radar.config import DEFAULT_CONFIG_PATH, load_settings
from daily_radar.db import Database
from daily_radar.llm import DeepSeekScreener, LLMConfigurationError, LLMBudgetExceeded
from tests.test_llm import llm_settings, make_item

spec = importlib.util.spec_from_file_location("dec9_recovery", Path(__file__).resolve().parents[1] / ".github/scripts/recover-dec9-timeout.py")
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)


class December9RecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = Database(self.root / "radar.db")
        self.db.initialize()
        self.screener = DeepSeekScreener(llm_settings(daily_token_limit=4_000_000, daily_cost_limit_usd=4), self.db, "Asia/Shanghai",
                                       opener=lambda *args, **kwargs: self.fail("No network request is allowed in recovery tests"))
        self.now = datetime(2026, 12, 9, 20, tzinfo=ZoneInfo("Asia/Shanghai"))

    def test_configuration_is_opt_in_date_bounded_and_does_not_edit_daily_defaults(self):
        before = DEFAULT_CONFIG_PATH.read_bytes()
        output = self.root / "github-env"
        env = {"EVENT_NAME": "workflow_dispatch", "FORCE_RUN": "true", "PHASE": "publish", "TARGET_DATE": "",
               "RUNNER_TEMP": str(self.root), "GITHUB_ENV": str(output),
               "DAILY_RADAR_LLM_DAILY_TOKEN_LIMIT": "4000000", "DAILY_RADAR_LLM_DAILY_COST_LIMIT_USD": "4"}
        with patch.dict(os.environ, env), patch.object(recovery, "datetime") as clock:
            clock.now.return_value = self.now
            for key, value in (("EVENT_NAME", "schedule"), ("FORCE_RUN", "false"), ("PHASE", "news"),
                               ("TARGET_DATE", "2026-12-08"), ("DAILY_RADAR_LLM_DAILY_COST_LIMIT_USD", "3")):
                with self.subTest(key=key), patch.dict(os.environ, {key: value}), self.assertRaises(LLMConfigurationError):
                    recovery.configure()
            self.assertFalse(output.exists())
            recovery.configure()
            config_path = Path(output.read_text().strip().split("=", 1)[1])
            config = yaml.safe_load(config_path.read_text())
            self.assertEqual(config["papers"]["announcement_lag_days"], 1)
            self.assertIsNone(config["news"]["calendar_lag_days"])
            self.assertEqual(config["llm"]["daily_cost_limit_usd"], 1)
            self.assertTrue(config["llm"]["paper_scope_gate_enabled"])
            clock.now.return_value = datetime(2026, 12, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
            with self.assertRaises(LLMConfigurationError):
                recovery.configure()
        self.assertEqual(DEFAULT_CONFIG_PATH.read_bytes(), before)

    def test_original_batch_reconstruction_requires_the_exact_saved_boundary(self):
        papers = []
        for index in range(14):
            item = make_item("paper")
            item.title += str(index)
            item.canonical_url += str(index)
            item.summary *= 6
            papers.append(item)
            self.db.save_screening_checkpoint(self.screener._checkpoint_key(item, "paper-triage"),
                                              {"candidate": index != 13})
            self.db.save_screening_checkpoint(self.screener._checkpoint_key(item, "paper-triage", abstract_chars=8000),
                                              {"candidate": index != 12})
            if index < 6:
                self.db.save_screening_checkpoint(self.screener._checkpoint_key(item, "paper"), {"selected": False})
        counts = dict(expected_total=14, expected_initial=13, expected_candidates=12, expected_completed=6)
        batch, label = recovery.reconstruct_batch(self.screener, papers, **counts)
        self.assertEqual(label, "002")
        self.assertEqual(batch, papers[6:12])
        with self.assertRaises(LLMConfigurationError):
            recovery.reconstruct_batch(self.screener, papers[:-1], **counts)
        self.db.save_screening_checkpoint(self.screener._checkpoint_key(papers[7], "paper"), {"selected": False})
        with self.assertRaisesRegex(LLMConfigurationError, "boundary"):
            recovery.reconstruct_batch(self.screener, papers, **counts)

    def test_interrupted_request_is_reserved_once_in_the_original_budget(self):
        self.db.record_llm_usage({"occurred_at": "2026-12-09T09:05:12+00:00", "local_date": recovery.DAY,
            "call_count": 114, "total_tokens": 1563080, "estimated_cost_usd": 2.812666,
            "purpose": "screen-paper-evidence-033e3-attempt-1", "status": "success"})
        batch = [make_item("paper") for _ in range(6)]
        with patch.object(recovery, "reconstruct_batch", return_value=(batch, "034")) as reconstruct:
            recovery.reserve_interrupted_call(self.screener, batch)
            used = self.db.llm_usage_summary(recovery.DAY)
            self.assertEqual(used["calls"], 115)
            self.assertGreater(used["estimated_cost_usd"], 2.812666)
            self.assertLessEqual(used["estimated_cost_usd"], 3)
            row = self.db.recent_llm_usage(1)[0]
            self.assertEqual(row["response_id"], recovery.MARKER)
            self.assertEqual(row["status"], "failed")
            self.assertIn("not confirmed billed usage", row["error"])
            recovery.reserve_interrupted_call(self.screener, batch)
            self.assertEqual(self.db.llm_usage_summary(recovery.DAY), used)
            reconstruct.assert_called_once()

    def test_unknown_ledger_aborts_before_reserving_or_spending(self):
        self.db.record_llm_usage({"local_date": recovery.DAY, "total_tokens": 10, "status": "success"})
        with self.assertRaises(LLMConfigurationError):
            recovery.reserve_interrupted_call(self.screener, [])
        self.assertEqual(self.db.llm_usage_summary(recovery.DAY)["calls"], 1)

    def test_collection_requires_saved_news_and_cannot_reset_budget_at_midnight(self):
        settings = load_settings()
        settings = replace(settings, database_path=self.db.path, llm=self.screener.settings,
                           papers=replace(settings.papers, announcement_lag_days=1),
                           news=replace(settings.news, calendar_lag_days=None))
        original = DeepSeekScreener._invoke
        with patch.object(recovery, "load_settings", return_value=settings), patch.object(recovery, "datetime") as clock, \
             patch.object(recovery, "radar_main") as cli, patch.object(recovery, "RadarPipeline") as pipeline:
            clock.now.return_value = self.now
            pipeline.return_value._has_successful_run_today.return_value = False
            with self.assertRaises(LLMConfigurationError):
                recovery.collect()
            cli.assert_not_called()
            pipeline.return_value._has_successful_run_today.return_value = True
            def midnight(*args):
                clock.now.return_value = datetime(2026, 12, 10, 0, tzinfo=ZoneInfo("Asia/Shanghai"))
                return self.screener._invoke("prompt", "test", 1, "paper")
            cli.side_effect = midnight
            with self.assertRaises(LLMBudgetExceeded):
                recovery.collect()
            self.assertIs(DeepSeekScreener._invoke, original)
            self.assertEqual(self.db.llm_usage_summary(recovery.DAY)["calls"], 0)


if __name__ == "__main__":
    unittest.main()

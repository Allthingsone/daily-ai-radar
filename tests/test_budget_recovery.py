import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from dataclasses import replace
from datetime import datetime, timezone
from http.client import IncompleteRead, RemoteDisconnected
from pathlib import Path
from unittest.mock import patch

from daily_radar.cli import main
from daily_radar.config import load_settings
from daily_radar.db import Database
from daily_radar.llm import DeepSeekScreener, LLMBudgetExceeded, LLMRequestError, LLMResponseError
from tests.test_llm import FakeResponse, llm_settings, make_item, paper_decision


class BrokenResponse(FakeResponse):
    def read(self):
        raise self.payload


class BudgetRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.database = Database(self.root / "radar.db")
        self.database.initialize()
        self.now = datetime(2026, 11, 27, 0, tzinfo=timezone.utc)

    def screener(self, opener, **overrides):
        return DeepSeekScreener(
            llm_settings(**overrides), self.database, "Asia/Shanghai",
            opener=opener, clock=lambda: self.now,
        )

    @staticmethod
    def response(request):
        prompt = json.loads(request.data)["messages"][1]["content"]
        candidates, _ = json.JSONDecoder().raw_decode(prompt.rsplit("候选数据：", 1)[1].strip())
        return FakeResponse({
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({
                "items": [paper_decision(id=item["id"]) for item in candidates],
            })}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
        })

    def test_interrupted_response_retries_only_pending_paper_and_reserves_usage(self):
        calls = []
        def opener(request, timeout):
            calls.append(json.loads(request.data))
            if len(calls) == 2:
                return BrokenResponse(IncompleteRead(b" "))
            return self.response(request)
        items = [make_item("paper"), make_item("paper")]
        items[1].canonical_url += "-2"
        items[1].title += " Part Two"
        screener = self.screener(opener, max_retries=1, paper_batch_size=1)
        screened = screener.screen(items, "paper")
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1]["messages"], calls[2]["messages"])
        self.assertTrue(all(item.metadata["llm_screening"]["selected"] for item in screened))
        rows = self.database.recent_llm_usage()
        failed = next(row for row in rows if row["status"] == "failed")
        self.assertIn("IncompleteRead", failed["error"])
        self.assertIn("reserved", failed["error"])
        self.assertEqual(failed["completion_tokens"], calls[1]["max_tokens"])
        self.assertGreater(failed["prompt_tokens"], 0)
        self.assertGreater(failed["estimated_cost_usd"], 0)
        self.assertEqual(self.database.llm_usage_summary("2026-11-27")["total_tokens"], failed["total_tokens"] + 400)
        screener.screen(screened, "paper")
        self.assertEqual(len(calls), 3)

    def test_process_interruption_leaves_a_committed_reservation_for_the_next_run(self):
        def interrupted(request, timeout):
            # An independent connection must already see the reservation before
            # the HTTP client can send a request or lose its response.
            saved = Database(self.database.path).recent_llm_usage()
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["status"], "failed")
            self.assertIn("request in flight", saved[0]["error"])
            self.assertEqual(saved[0]["completion_tokens"], json.loads(request.data)["max_tokens"])
            raise KeyboardInterrupt("runner interrupted while awaiting provider")
        with self.assertRaises(KeyboardInterrupt):
            self.screener(interrupted, daily_cost_limit_usd=0.04).screen([make_item("paper")], "paper")
        used = Database(self.database.path).llm_usage_summary("2026-11-27")
        self.assertEqual(used["calls"], 1)
        self.assertGreater(used["estimated_cost_usd"], 0)
        self.assertLessEqual(used["estimated_cost_usd"], 0.04)
        with self.assertRaises(LLMBudgetExceeded):
            self.screener(lambda *args, **kwargs: self.fail("must stop before HTTP"),
                          daily_cost_limit_usd=0.04).screen([make_item("paper")], "paper")
        self.assertEqual(self.database.llm_usage_summary("2026-11-27"), used)

    def test_provider_usage_settles_the_same_row_without_double_counting(self):
        reserved_ids = []
        def completed(request, timeout):
            saved = Database(self.database.path).recent_llm_usage()
            reserved_ids.append(saved[0]["id"])
            self.assertGreater(saved[0]["total_tokens"], 200)
            return self.response(request)
        self.screener(completed).screen([make_item("paper")], "paper")
        rows = self.database.recent_llm_usage()
        self.assertEqual([row["id"] for row in rows], reserved_ids)
        self.assertEqual(rows[0]["status"], "success")
        self.assertEqual(rows[0]["error"], "")
        used = self.database.llm_usage_summary("2026-11-27")
        self.assertEqual((used["calls"], used["successful_calls"], used["total_tokens"]), (1, 1, 200))

    def test_persistent_connection_failure_remains_bounded_and_cannot_publish(self):
        calls = []
        def opener(request, timeout):
            calls.append(request)
            return BrokenResponse(RemoteDisconnected("connection closed"))
        screener = self.screener(opener, max_retries=1)
        with self.assertRaisesRegex(LLMResponseError, "2 attempt"):
            screener.screen([make_item("paper")], "paper")
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.database.llm_usage_summary("2026-11-27")["failed_calls"], 2)
        self.assertEqual(self.database.list_items(eligible_only=True), [])

    def test_unknown_usage_reservation_stops_retry_at_cost_limit(self):
        calls = []
        def opener(request, timeout):
            calls.append(request)
            return BrokenResponse(IncompleteRead(b" "))
        screener = self.screener(opener, max_retries=1, daily_cost_limit_usd=0.04)
        with self.assertRaises(LLMBudgetExceeded):
            screener.screen([make_item("paper")], "paper")
        self.assertEqual(len(calls), 1)
        self.assertLessEqual(self.database.llm_usage_summary("2026-11-27")["estimated_cost_usd"], 0.04)

    def test_new_token_ceiling_can_resume_prior_500k_day_but_cost_cap_still_stops(self):
        self.database.record_llm_usage({
            "occurred_at": self.now.isoformat(), "local_date": "2026-11-27",
            "provider": "deepseek", "model": "deepseek-v4-pro", "purpose": "existing",
            "total_tokens": 500_000, "estimated_cost_usd": 0.54, "status": "success",
        })
        calls = []
        def opener(request, timeout):
            calls.append(request)
            return self.response(request)
        self.screener(opener).screen([make_item("paper")], "paper")
        self.assertEqual(len(calls), 1)
        self.database.record_llm_usage({
            "occurred_at": self.now.isoformat(), "local_date": "2026-11-27",
            "provider": "deepseek", "model": "deepseek-v4-pro", "purpose": "existing",
            "estimated_cost_usd": 0.46, "status": "success",
        })
        new_paper = make_item("paper")
        new_paper.canonical_url += "-new"
        with self.assertRaises(LLMBudgetExceeded):
            self.screener(opener).screen([new_paper], "paper")
        self.assertEqual(len(calls), 1)

    def test_cli_marks_only_budget_failure_and_preserves_failed_exit_status(self):
        settings = replace(load_settings(), database_path=self.database.path)
        output = self.root / "step-output"
        for error, expected in [(LLMBudgetExceeded("limit"), "budget_exhausted=true\n"),
                                (LLMRequestError("temporary"), "")]:
            with self.subTest(error=type(error).__name__):
                output.write_text("existing=true\n")
                with patch("daily_radar.cli.load_settings", return_value=settings), \
                     patch("daily_radar.cli.RadarPipeline") as pipeline, \
                     patch.dict(os.environ, {"GITHUB_OUTPUT": str(output)}), \
                     redirect_stderr(io.StringIO()):
                    pipeline.return_value.collect.side_effect = error
                    self.assertEqual(main(["collect", "--kind", "publish"]), 2)
                self.assertEqual(output.read_text(), "existing=true\n" + expected)


if __name__ == "__main__":
    unittest.main()

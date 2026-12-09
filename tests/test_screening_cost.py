import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from daily_radar.db import Database
from daily_radar.llm import DeepSeekScreener, LLMBudgetExceeded, LLMResponseError
from tests.test_llm import FakeResponse, llm_settings, make_item, paper_decision


class ScreeningCostTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Database(Path(directory.name) / "radar.db")
        self.database.initialize()
        self.calls = []
        self.repair_result = {"evidence_ids": ["s001"]}
        self.truncate_full = False
        self.fail_full = False

    def screener(self, **overrides):
        return DeepSeekScreener(
            llm_settings(**overrides), self.database, "Asia/Shanghai",
            opener=self.opener, clock=lambda: datetime(2026, 12, 9, 7, tzinfo=timezone.utc),
        )

    def opener(self, request, timeout):
        body = json.loads(request.data)
        self.calls.append(body)
        prompt = body["messages"][1]["content"]
        finish = "stop"
        if "校验证据数据：" in prompt:
            value = self.repair_result
        else:
            items, _ = json.JSONDecoder().raw_decode(prompt.rsplit("候选数据：", 1)[1].strip())
            if items[0]["id"].startswith("t"):
                full = not items[0]["abstract_is_truncated"]
                if full and self.fail_full:
                    value = {"items": []}
                else:
                    value = {"items": [{
                        "id": item["id"],
                        "candidate": item["abstract_is_truncated"] or "unseen objects" in item["abstract_excerpt"],
                        "confidence": 0.9,
                    } for item in items]}
                if full and self.truncate_full:
                    self.truncate_full = False
                    finish = "length"
            else:
                value = {"items": [paper_decision(id=item["id"], evidence=["not an exact excerpt"]) for item in items]}
        return FakeResponse({
            "choices": [{"finish_reason": finish, "message": {"content": json.dumps(value)}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
        })

    @staticmethod
    def papers():
        relevant = make_item("paper")
        unrelated = make_item("paper")
        unrelated.canonical_url += "-unrelated"
        unrelated.title = "Representations in an image classifier"
        unrelated.summary = "We learn representations from limited data. We only evaluate image classification, without actions or control."
        return [relevant, unrelated]

    def test_full_abstract_excludes_unrelated_without_rescreening_completed_items(self):
        screener = self.screener(paper_triage_abstract_chars=35)
        screened = screener.screen_papers_two_stage(self.papers())
        self.assertEqual(len(self.calls), 4)  # excerpt, full triage, strict, evidence
        self.assertEqual([call["thinking"]["type"] for call in self.calls], ["disabled", "disabled", "enabled", "disabled"])
        self.assertEqual(self.calls[2]["reasoning_effort"], "max")
        self.assertTrue(screened[0].metadata["llm_screening"]["selected"])
        self.assertFalse(screened[1].metadata["llm_screening"]["selected"])
        self.assertEqual(screened[1].metadata["paper_triage"]["input_scope"], "expanded-abstract")
        self.database = Database(self.database.path)
        self.screener(paper_triage_abstract_chars=35).screen_papers_two_stage(self.papers())
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.database.llm_usage_summary("2026-12-09")["total_tokens"], 800)

    def test_full_triage_split_keeps_full_text_and_bills_truncated_call(self):
        self.truncate_full = True
        result = self.screener(paper_triage_abstract_chars=35).screen_papers_two_stage(self.papers())
        full_calls = self.calls[1:4]
        for call in full_calls:
            prompt = call["messages"][1]["content"]
            items = json.loads(prompt.rsplit("候选数据：", 1)[1])
            self.assertTrue(all(not item["abstract_is_truncated"] for item in items))
        self.assertFalse(result[1].metadata["llm_screening"]["selected"])
        self.assertEqual(self.database.llm_usage_summary("2026-12-09")["failed_calls"], 1)

    def test_full_triage_failure_never_becomes_empty_success(self):
        self.fail_full = True
        with self.assertRaises(LLMResponseError):
            self.screener(paper_triage_abstract_chars=35).screen_papers_two_stage(self.papers())
        self.assertEqual(self.database.list_items(eligible_only=True), [])
        self.assertTrue(all(call["thinking"]["type"] == "disabled" for call in self.calls))

    def test_evidence_repair_cannot_change_decisions_or_invent_spans(self):
        invalid = [
            {"evidence_ids": ["unknown"]}, {"evidence_ids": []},
            {"evidence_ids": ["s001", "s001"]}, {"evidence_ids": [["s001"]]},
            {"evidence_ids": ["s001"], "selected": False},
        ]
        for index, value in enumerate(invalid):
            with self.subTest(value=value):
                self.repair_result = value
                item = make_item("paper")
                item.canonical_url += str(index)
                screener = self.screener()
                with self.assertRaises(LLMResponseError):
                    screener.screen([item], "paper")
                key = screener._checkpoint_key(item, "paper")
                self.assertIsNone(self.database.screening_checkpoint(key))
                self.assertIsNotNone(self.database.screening_draft(key))
        self.assertEqual(self.database.list_items(eligible_only=True), [])

    def test_repair_budget_stop_preserves_draft_and_does_not_rescreen(self):
        screener = self.screener(daily_token_limit=1_000_000, daily_cost_limit_usd=10)
        item = make_item("paper")
        self.repair_result = {"evidence_ids": []}
        with self.assertRaises(LLMResponseError):
            screener.screen([item], "paper")
        calls = len(self.calls)
        with self.assertRaises(LLMBudgetExceeded):
            self.screener(daily_token_limit=400).screen([item], "paper")
        self.assertEqual(len(self.calls), calls)
        self.repair_result = {"evidence_ids": ["s001"]}
        result = self.screener().screen([item], "paper")[0]
        self.assertEqual(len(self.calls), calls + 1)
        self.assertEqual(self.calls[-1]["thinking"]["type"], "disabled")
        self.assertEqual(result.metadata["summary_zh"], paper_decision()["summary_zh"])
        self.assertEqual(result.metadata["llm_screening"]["importance_score"], 85)

    def test_spans_are_bounded_exact_and_limited_to_supplied_input(self):
        item = make_item("paper")
        item.summary = ("word " * 2000) + "hidden-only-suffix"
        spans = self.screener()._evidence_spans(item)
        supplied = " ".join((item.title[:1000] + " " + item.summary[:8000]).split())
        for span in spans.values():
            self.assertLessEqual(len(span), 160)
            self.assertLessEqual(len(span.split()), 20)
            self.assertIn(span, supplied)
            self.assertNotIn("hidden-only-suffix", span)
        item.title = "中文消息"
        item.summary = "模型在机器人任务中改善泛化能力" * 30 + "。也报告了完整评测。"
        spans = self.screener()._evidence_spans(item)
        self.assertTrue(any("机器人" in text for text in spans.values()))
        for span in spans.values():
            self.assertLessEqual(len(span), 160)
            self.assertIn(span, item.title + " " + item.summary)


if __name__ == "__main__":
    unittest.main()

import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from daily_radar.db import Database
from daily_radar.llm import DeepSeekScreener, LLMResponseError
from tests.test_llm import FakeResponse, llm_settings, make_item, news_decision, paper_decision


def papers():
    result = [make_item("paper"), make_item("paper")]
    for index, item in enumerate(result):
        item.canonical_url += f"-{index}"
        item.title += f" Study {index}"
    return result


class ScreeningResumeTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.database = Database(Path(self.directory.name) / "radar.db")
        self.database.initialize()
        self.calls = []
        self.prompts = []
        self.requests = []
        self.bad_responses = 0
        self.bad_field = "evidence"
        self.missing_triage = False
        self.now = datetime(2026, 9, 26, tzinfo=timezone.utc)

    def opener(self, request, timeout):
        body = json.loads(request.data)
        self.requests.append(body)
        prompt = body["messages"][1]["content"]
        self.prompts.append(prompt)
        if "校验证据数据：" in prompt:
            data, _ = json.JSONDecoder().raw_decode(prompt.rsplit("校验证据数据：", 1)[1].strip())
            spans = data["source_spans"]
            self.calls.append([{"title": next(iter(spans.values())), "evidence_repair": True}])
            if self.bad_responses:
                self.bad_responses -= 1
                ids = ["nonexistent"]
            else:
                ids = [key for key, text in spans.items() if "learned action representations" in text][:1]
            return FakeResponse({
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"evidence_ids": ids})}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
            })
        candidates, _ = json.JSONDecoder().raw_decode(prompt.rsplit("候选数据：", 1)[1].strip())
        self.calls.append(candidates)
        values = []
        for item in candidates:
            if item["id"].startswith("t"):
                if item["title"].endswith("Study 1") and self.missing_triage:
                    self.missing_triage = False
                    continue
                values.append({"id": item["id"], "candidate": True, "confidence": 0.9})
            else:
                decision = paper_decision(id=item["id"])
                if item["title"].endswith("Study 1") and self.bad_responses:
                    self.bad_responses -= 1
                    if self.bad_field == "long-evidence":
                        decision["evidence"] = [" ".join(["word"] * 21)]
                    elif self.bad_field == "boolean":
                        decision["is_vla"] = "true"
                    elif self.bad_field == "score":
                        decision["dimension_scores"]["method_novelty"] = 101
                    elif self.bad_field == "missing-id":
                        continue
                    else:
                        decision["evidence"] = ["a paraphrase that is absent from the paper"]
                values.append(decision)
        return FakeResponse({
            "id": f"response-{len(self.calls)}", "model": "deepseek-v4-pro",
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"items": values})}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
        })

    def screener(self, **overrides):
        return DeepSeekScreener(
            llm_settings(**overrides), self.database, "Asia/Shanghai", opener=self.opener,
            clock=lambda: self.now,
        )

    def test_bad_excerpt_retries_only_the_offending_paper(self):
        self.bad_responses = 2
        result = self.screener(max_retries=1).screen(papers(), "paper")
        self.assertEqual([len(call) for call in self.calls], [2, 1, 1])
        self.assertIn("a paraphrase that is absent from the paper", self.prompts[1])
        self.assertTrue(all(call[0]["title"].endswith("Study 1") for call in self.calls[1:]))
        self.assertTrue(all(item.metadata["llm_screening"]["selected"] for item in result))
        self.assertEqual(self.requests[0]["thinking"], {"type": "enabled"})
        for request in self.requests[1:]:
            self.assertEqual(request["thinking"], {"type": "disabled"})
            self.assertEqual(request["max_tokens"], 1024)
        self.assertIsNone(self.database.screening_draft(self.screener()._checkpoint_key(papers()[1], "paper")))
        self.screener().screen(papers(), "paper")
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.database.llm_usage_summary("2026-09-26")["total_tokens"], 600)

    def test_field_errors_and_missing_rows_retry_only_the_offending_paper(self):
        for field in ("long-evidence", "boolean", "score", "missing-id"):
            with self.subTest(field=field):
                self.bad_field = field
                self.bad_responses = 1
                self.calls.clear()
                items = papers()
                for item in items:
                    item.canonical_url += "-" + field
                result = self.screener(max_retries=1).screen(items, "paper")
                self.assertEqual([len(call) for call in self.calls], [2, 1])
                self.assertTrue(self.calls[-1][0]["title"].endswith("Study 1"))
                self.assertTrue(all(item.metadata["llm_screening"]["selected"] for item in result))

    def test_missing_triage_row_preserves_valid_rows_and_retries_only_missing_one(self):
        self.missing_triage = True
        result = self.screener(max_retries=1).screen_papers_two_stage(papers())
        self.assertEqual([len(call) for call in self.calls], [2, 1, 2])
        self.assertTrue(self.calls[1][0]["title"].endswith("Study 1"))
        self.assertEqual(len(result), 2)

    def test_persistent_schema_error_keeps_valid_sibling_checkpoint_and_usage(self):
        self.bad_field = "long-evidence"
        self.bad_responses = 3
        with self.assertRaisesRegex(LLMResponseError, "supplied span IDs"):
            self.screener(max_retries=1).screen(papers(), "paper")
        self.assertEqual([len(call) for call in self.calls], [2, 1, 1])
        self.assertEqual(self.database.stats()["total"], 0)
        self.screener().screen(papers(), "paper")
        self.assertEqual([len(call) for call in self.calls], [2, 1, 1, 1])
        self.assertEqual(self.database.llm_usage_summary("2026-09-26")["total_tokens"], 800)

    def test_cross_day_state_reuses_exact_decisions_without_moving_billed_usage(self):
        calls = []
        def opener(request, timeout):
            calls.append(request)
            return FakeResponse({
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"items": [
                    news_decision("model-release", id="n001-000", is_major_foundation_model=True),
                ]})}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
            })
        def screen(summary_suffix=""):
            item = make_item("news")
            item.summary += summary_suffix
            return DeepSeekScreener(llm_settings(), self.database, "Asia/Shanghai", opener=opener, clock=lambda: self.now).screen([item], "news")
        screen()
        self.assertEqual(len(calls), 1)
        self.now = datetime(2026, 9, 27, tzinfo=timezone.utc)
        self.database = Database(self.database.path)
        screen()
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.database.llm_usage_summary("2026-09-27")["total_tokens"], 0)
        self.assertEqual(self.database.llm_usage_summary("2026-09-26")["total_tokens"], 200)
        screen(" New model details were announced.")
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.database.llm_usage_summary("2026-09-27")["total_tokens"], 200)

    def test_ambiguous_or_foreign_response_ids_are_not_treated_as_missing_rows(self):
        for rows in ([{"id": "other"}], [{"id": "expected"}, {"id": "expected"}], [{}]):
            with self.subTest(rows=rows), self.assertRaises(LLMResponseError):
                self.screener()._response_entries(json.dumps({"items": rows}), ["expected"], allow_missing=True)

    def test_failed_run_resumes_triage_and_valid_final_decisions(self):
        self.bad_responses = 3
        with self.assertRaisesRegex(LLMResponseError, "supplied span IDs"):
            self.screener(max_retries=1).screen_papers_two_stage(papers())
        self.assertEqual([len(call) for call in self.calls], [2, 2, 1, 1])
        self.assertEqual(self.database.stats()["total"], 0)
        self.assertIsNotNone(self.database.screening_draft(self.screener()._checkpoint_key(papers()[1], "paper")))
        # A fresh process/database connection restores all validated work,
        # while the failed item's draft needs only an evidence extraction.
        self.database = Database(self.database.path)
        resumed = self.screener().screen_papers_two_stage(papers())
        self.assertEqual([len(call) for call in self.calls], [2, 2, 1, 1, 1])
        self.assertTrue(self.calls[-1][0]["title"].endswith("Study 1"))
        self.assertTrue(self.calls[-1][0]["evidence_repair"])
        self.assertEqual(len(resumed), 2)
        self.assertEqual(self.database.llm_usage_summary("2026-09-26")["total_tokens"], 1000)
        self.assertEqual(self.database.llm_usage_summary("2026-09-25")["total_tokens"], 0)

    def test_content_and_policy_changes_invalidate_checkpoints(self):
        self.screener().screen_papers_two_stage(papers())
        self.assertEqual(len(self.calls), 2)
        self.screener().screen_papers_two_stage(papers())
        self.assertEqual(len(self.calls), 2)
        changed = papers()
        changed[0].summary += " Additional experiments are reported."
        self.screener().screen_papers_two_stage(changed)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual([len(call) for call in self.calls[-2:]], [1, 1])
        self.screener(prompt_version="new-policy").screen_papers_two_stage(papers())
        self.assertEqual(len(self.calls), 6)

    def test_invalid_evidence_is_never_cached_as_a_selected_result(self):
        self.bad_responses = 3
        item = papers()[1]
        screener = self.screener(max_retries=1)
        with self.assertRaises(LLMResponseError):
            screener.screen([item], "paper")
        self.assertIsNone(self.database.screening_checkpoint(screener._checkpoint_key(item, "paper")))
        self.assertEqual(self.database.list_items(eligible_only=True), [])


if __name__ == "__main__":
    unittest.main()

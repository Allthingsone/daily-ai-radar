import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from daily_radar.config import load_settings
from daily_radar.db import Database
from daily_radar.llm import DeepSeekScreener, LLMResponseError
from tests.test_llm import FakeResponse, llm_settings, make_item, paper_decision, method_reference_decision


class ScopeGateTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = Database(Path(self.directory.name) / "radar.db")
        self.db.initialize()
        self.calls = []
        self.scope_routes = {}
        self.truncate_scope = False
        self.omit_scope_once = False
        self.fail_scope = False

    def item(self, name):
        item = make_item("paper")
        item.title = name
        item.canonical_url += "-" + name
        return item

    def opener(self, request, timeout):
        body = json.loads(request.data)
        prompt = body["messages"][1]["content"]
        values, _ = json.JSONDecoder().raw_decode(prompt.rsplit("候选数据：", 1)[1].strip())
        scope = "# 完整摘要的研究范围核验" in prompt
        stage = "scope" if scope else "triage" if body["thinking"]["type"] == "disabled" else "strict"
        self.calls.append((stage, values, body))
        finish = "stop"
        if scope:
            rows = []
            for item in values:
                route, confidence = self.scope_routes.get(item["title"], ("direct", 0.95))
                rows.append({"id": item["id"], "candidate": route != "exclude", "route": route, "confidence": confidence})
            if self.truncate_scope:
                self.truncate_scope = False
                finish = "length"
            if self.omit_scope_once:
                self.omit_scope_once = False
                rows = rows[:1]
            if self.fail_scope:
                rows = []
        elif stage == "triage":
            rows = [{"id": item["id"], "candidate": True, "confidence": 0.5} for item in values]
        else:
            rows = [
                ({"id": item["id"], "selected": False, "reason_code": "out_of_scope"}
                 if item["title"].startswith("uncertain") else
                 method_reference_decision(id=item["id"]) if item["title"] == "method" else
                 paper_decision(id=item["id"]))
                for item in values
            ]
        return FakeResponse({
            "choices": [{"finish_reason": finish, "message": {"content": json.dumps({"items": rows})}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 100, "total_tokens": 200},
        })

    def screener(self):
        return DeepSeekScreener(llm_settings(paper_scope_gate_enabled=True), self.db, "Asia/Shanghai",
                               opener=self.opener, clock=lambda: datetime(2026, 12, 9, 12, tzinfo=timezone.utc))

    def test_clear_exclusions_never_reach_thinking_and_neighbouring_methods_remain(self):
        self.assertTrue(load_settings().llm.paper_scope_gate_enabled)
        self.scope_routes = {"unrelated": ("exclude", 0.99), "method": ("method", 0.95),
                             "uncertain": ("uncertain", 0.5), "uncertain-low": ("exclude", 0.7)}
        items = [self.item(name) for name in ("direct", "method", "unrelated", "uncertain", "uncertain-low")]
        items[2].summary = "We evaluate language-only reasoning on mathematics, without control tasks."
        screened = self.screener().screen_papers_two_stage(items)
        self.assertEqual([stage for stage, _, _ in self.calls], ["triage", "scope", "strict"])
        self.assertEqual({row["title"] for row in self.calls[-1][1]}, {"direct", "method", "uncertain", "uncertain-low"})
        self.assertEqual(self.calls[1][2]["max_tokens"], 4096)
        self.assertNotIn("reasoning_effort", self.calls[1][2])
        self.assertEqual(self.calls[-1][2]["reasoning_effort"], "max")
        self.assertTrue(screened[1].metadata["llm_screening"]["selected"])
        self.assertEqual(screened[1].category, "method-reference")
        self.assertFalse(screened[2].metadata["llm_screening"]["selected"])
        self.assertEqual(screened[3].metadata["llm_screening"]["output_format"], "compact-rejection-v1")
        self.assertEqual(screened[3].metadata["summary_zh"], "")
        self.assertIn("compact-rejection-v1", self.calls[-1][2]["messages"][1]["content"])
        self.assertEqual(self.db.llm_usage_summary("2026-12-09")["total_tokens"], 600)
        self.screener().screen_papers_two_stage([self.item(name) if name != "unrelated" else items[2]
                                              for name in ("direct", "method", "unrelated", "uncertain", "uncertain-low")])
        self.assertEqual(len(self.calls), 3)

    def test_existing_validated_decisions_and_old_full_exclusions_are_reused(self):
        screener = self.screener()
        items = [self.item(name) for name in ("completed", "old-excluded", "pending")]
        for item in items:
            self.db.save_screening_checkpoint(screener._checkpoint_key(item, "paper-triage"), {"candidate": True, "confidence": 0.8})
        self.db.save_screening_checkpoint(screener._checkpoint_key(items[0], "paper"),
            screener._normalize_decision(paper_decision(), "paper"))
        self.db.save_screening_checkpoint(screener._checkpoint_key(items[1], "paper-triage", abstract_chars=8000),
            {"candidate": False, "confidence": 0.99})
        result = screener.screen_papers_two_stage(items)
        self.assertEqual([stage for stage, _, _ in self.calls], ["scope", "strict"])
        self.assertTrue(all([row["title"] for row in values] == ["pending"] for _, values, _ in self.calls))
        self.assertTrue(result[0].metadata["llm_screening"]["selected"])
        self.assertFalse(result[1].metadata["llm_screening"]["selected"])

    def test_split_and_missing_scope_items_keep_full_abstract_and_valid_siblings(self):
        for mode in ("truncate_scope", "omit_scope_once"):
            with self.subTest(mode=mode):
                self.calls.clear()
                setattr(self, mode, True)
                items = [self.item(mode + name) for name in ("first", "second")]
                for item in items:
                    item.summary += " This is meaningful full-abstract context." * 20
                self.screener().screen_papers_two_stage(items)
                scope_calls = [values for stage, values, _ in self.calls if stage == "scope"]
                self.assertEqual([len(values) for values in scope_calls], [2, 1, 1] if mode == "truncate_scope" else [2, 1])
                for values in scope_calls:
                    self.assertTrue(all(len(row["abstract_excerpt"]) > 480 and not row["abstract_is_truncated"] for row in values))

    def test_scope_errors_do_not_become_successful_empty_results(self):
        self.fail_scope = True
        with self.assertRaises(LLMResponseError):
            self.screener().screen_papers_two_stage([self.item("pending")])
        self.assertNotIn("strict", [stage for stage, _, _ in self.calls])
        self.assertEqual(self.db.list_items(eligible_only=True), [])

    def test_incomplete_input_is_kept_and_inconsistent_scope_responses_fail(self):
        screener = self.screener()
        raw = {"id": "x", "candidate": False, "route": "exclude", "confidence": 0.99}
        for summary in ("", "a" * 8001):
            item = self.item("incomplete")
            item.summary = summary
            self.assertTrue(screener._normalize_scope_decision(raw, item)["candidate"])
        for extra in ({"candidate": "false"}, {"route": "direct"}, {"route": []}, {"confidence": 5}):
            with self.subTest(extra=extra), self.assertRaises(LLMResponseError):
                screener._normalize_scope_decision({**raw, **extra}, self.item("x"))

    def test_compact_rejections_cannot_bypass_selected_item_validation(self):
        good = {"id": "x", "selected": False, "reason_code": "out_of_scope"}
        screener = self.screener()
        self.assertFalse(screener._normalize_decision(good, "paper")["selected"])
        for extra in ({"selected": True}, {"selected": "false"}, {"reason_code": "anything"},
                      {"reason_code": []}, {"summary_zh": "unexpected"}):
            with self.subTest(extra=extra), self.assertRaises(LLMResponseError):
                screener._normalize_decision({**good, **extra}, "paper")

    def test_semantic_checkpoint_keys_match_the_previous_committed_version(self):
        screener = self.screener()
        expected = {
            "paper": "3c8f3c2942c45a4ed49c7c7bd51864bdf518ae940ca32ea0d465748ccc44aed0",
            "paper-triage": "3b40e0c9f7a2dbe6244601416ff6cde890ccdb4355fd5588e1bf61fedcf03e8c",
            "news": "fa12352c55bf519a8b483925bd3743a2dcf0b8283acc29175f454cc34b3f2d8f",
        }
        for kind, value in expected.items():
            self.assertEqual(screener._checkpoint_key(make_item("news" if kind == "news" else "paper"), kind), value)
        item = make_item("paper")
        self.assertNotEqual(screener._checkpoint_key(item, "paper-scope", abstract_chars=8000),
                            screener._checkpoint_key(item, "paper-triage", abstract_chars=8000))


if __name__ == "__main__":
    unittest.main()

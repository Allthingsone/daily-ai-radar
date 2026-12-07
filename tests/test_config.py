import os
import unittest
from unittest.mock import patch

from daily_radar.config import LLMSettings, PaperSettings, load_settings, load_sources


class ConfigTests(unittest.TestCase):
    def test_user_agent_can_be_supplied_by_cloud_environment(self):
        expected = "DailyAIRadar/test (contact: radar@example.com)"
        with patch.dict(os.environ, {"DAILY_RADAR_USER_AGENT": expected}):
            self.assertEqual(load_settings().network.user_agent, expected)

    def test_deepseek_secret_and_best_mode_are_loaded(self):
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-key"}, clear=False):
            settings = load_settings()
        self.assertEqual(settings.llm.api_key, "test-key")
        self.assertEqual(settings.llm.model, "deepseek-v4-pro")
        self.assertTrue(settings.llm.thinking_enabled)
        self.assertEqual(settings.llm.reasoning_effort, "max")
        self.assertEqual(settings.llm.max_output_tokens, 32768)
        self.assertEqual(settings.llm.news_batch_size, 8)
        self.assertEqual(settings.llm.paper_batch_size, 6)
        self.assertEqual(settings.llm.paper_triage_batch_size, 80)
        self.assertEqual(settings.llm.paper_triage_abstract_chars, 480)
        self.assertEqual(settings.llm.daily_token_limit, 1_000_000)
        self.assertEqual(LLMSettings().daily_token_limit, 1_000_000)
        self.assertEqual(settings.llm.daily_cost_limit_usd, 1.0)
        self.assertEqual(settings.papers.page_size, 200)
        self.assertEqual(settings.papers.page_delay_seconds, 3.0)
        self.assertTrue(settings.llm.news_prompt_path.is_file())
        self.assertTrue(settings.llm.paper_triage_prompt_path.is_file())
        self.assertEqual(settings.llm.prompt_version, "2026-12-07-v7")
        self.assertEqual(settings.llm.prompt_version, LLMSettings().prompt_version)

    def test_language_retrieval_and_multimedia_categories_remain_collected(self):
        for papers in (load_settings().papers, PaperSettings()):
            for category in ("cs.RO", "cs.CL", "cs.IR", "cs.MM"):
                self.assertIn(category, papers.categories)

    def test_ranked_community_sources_use_dedicated_adapters(self):
        settings = load_settings()
        sources = {source.id: source for source in load_sources(settings.sources_path)}
        self.assertEqual(sources["hacker-news-top"].adapter, "hackernews")
        self.assertEqual(sources["juejin-ai-hot"].adapter, "juejin-hot")
        self.assertNotIn("csdn-hot", sources)
        self.assertGreater(sources["hacker-news-top"].community_min_points, 0)
        self.assertGreater(sources["juejin-ai-hot"].community_rank_limit, 0)


if __name__ == "__main__":
    unittest.main()

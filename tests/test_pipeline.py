import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from daily_radar.config import LLMSettings, load_settings
from daily_radar.db import Database
from daily_radar.eligibility import LLM_SCREENING_RULE_VERSION
from daily_radar.models import CollectionResult, RadarItem, RunSummary
from daily_radar.pipeline import RadarPipeline
from daily_radar.time_windows import NEWS_COLLECTION_VERSION, PAPER_COLLECTION_VERSION, paper_reference
from zoneinfo import ZoneInfo


def news_details(settings, now):
    return {
        "prompt_version": settings.llm.prompt_version,
        "news_collection_version": NEWS_COLLECTION_VERSION,
        "news_date": paper_reference(now, settings.timezone, settings.news.calendar_lag_days).astimezone(ZoneInfo(settings.timezone)).date().isoformat(),
    }


def paper(identifier, title):
    url = f"https://arxiv.org/abs/{identifier}"
    return RadarItem(
        kind="paper",
        title=title,
        summary="A public abstract supplied by the arXiv API.",
        url=url,
        canonical_url=url,
        source_id="arxiv",
        source_name="arXiv",
        source_tier=1,
        source_type="paper-api",
        source_focus=1.0,
        published_at=datetime.now(timezone.utc),
        external_id=identifier,
        metadata={
            "published_at_verified": True,
            "is_new_submission": True,
        },
    )


class FakeArxivCollector:
    items = [paper("2608.00001", "Relevant"), paper("2608.00002", "Unrelated")]

    def __init__(self, *args, **kwargs):
        pass

    def daily_window(self, now):
        return now - timedelta(days=1), now + timedelta(days=1)

    def collect(self, now=None):
        for item in self.items:
            item.published_at = now - timedelta(hours=12)
        return CollectionResult(
            source_id="arxiv",
            source_name="arXiv",
            source_url="https://export.arxiv.org/api/query",
            final_url="https://export.arxiv.org/api/query",
            http_status=200,
            domain_match=True,
            items=self.items,
        )


class FailedArxivCollector(FakeArxivCollector):
    def collect(self, now=None):
        return CollectionResult(
            source_id="arxiv",
            source_name="arXiv",
            source_url="https://export.arxiv.org/api/query",
            error="RuntimeError: today's arXiv announcement is not available yet",
            domain_match=False,
        )


class FakeListingArxivCollector(FakeArxivCollector):
    def collect(self, now=None):
        announced_at = datetime(2026, 9, 14, 0, 0, tzinfo=timezone.utc)
        source_url = "https://arxiv.org/list/cs.AI/new"
        items = [paper("2609.12000", "Relevant"), paper("2609.12001", "Unrelated")]
        for item in items:
            item.published_at = announced_at
            item.source_type = "paper-list"
            item.metadata.update({
                "collection_method": "arxiv-new-list", "arxiv_id": item.external_id,
                "announcement_listing_url": source_url, "announcement_listing_date": "2026-09-14",
                "announcement_batch_at": announced_at.isoformat(), "announcement_type": "new",
            })
        return CollectionResult(
            source_id="arxiv", source_name="arXiv", source_url=source_url, final_url=source_url,
            http_status=200, domain_match=True, items=items,
            details={"collection_method": "arxiv-new-list", "api_error": "HTTP Error 429"},
        )


class FakeTwoStageScreener:
    def ensure_ready(self):
        pass

    def screen_papers_two_stage(self, items):
        values = list(items)
        for index, item in enumerate(values):
            candidate = index == 0
            item.metadata["paper_triage"] = {"candidate": candidate}
            item.metadata["llm_screening"] = {
                "selected": candidate,
                "rule_version": LLM_SCREENING_RULE_VERSION,
                "prompt_version": LLMSettings().prompt_version,
            }
            item.score = 90 if candidate else 0
        return values


class PipelinePaperTests(unittest.TestCase):
    def test_verified_listing_fallback_reaches_the_same_two_stage_screening(self):
        fixed = datetime(2026, 9, 16, 2, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            settings = replace(load_settings(), database_path=database.path)
            pipeline = RadarPipeline(settings, database)
            pipeline.screener = FakeTwoStageScreener()
            with patch("daily_radar.pipeline.ArxivCollector", FakeListingArxivCollector), patch(
                "daily_radar.pipeline.datetime"
            ) as clock:
                clock.now.return_value = fixed
                summary = pipeline.collect_papers()
            self.assertEqual(summary.sources_failed, 0)
            self.assertEqual(summary.fetched, 2)
            self.assertEqual(summary.accepted, 1)
            self.assertEqual(summary.details["verified_new_submissions"], 2)
            self.assertEqual(summary.details["collection_method"], "arxiv-new-list")
            self.assertEqual(summary.details["api_error"], "HTTP Error 429")
            self.assertEqual(database.stats()["papers"], 2)

    def test_pipeline_uses_two_stage_screening_for_every_verified_daily_paper(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            settings = replace(load_settings(), database_path=database.path)
            pipeline = RadarPipeline(settings, database)
            pipeline.screener = FakeTwoStageScreener()

            with patch("daily_radar.pipeline.ArxivCollector", FakeArxivCollector):
                summary = pipeline.collect_papers()

            self.assertEqual(summary.fetched, 2)
            self.assertEqual(summary.accepted, 1)
            self.assertEqual(summary.details["verified_new_submissions"], 2)
            self.assertEqual(summary.details["triage_candidates"], 1)
            self.assertEqual(summary.details["triage_rejected"], 1)
            self.assertEqual(summary.details["prompt_version"], settings.llm.prompt_version)
            self.assertEqual(database.stats()["papers"], 2)

    def test_all_pipeline_stops_before_news_tokens_when_arxiv_is_too_early(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            settings = replace(load_settings(), database_path=database.path)
            pipeline = RadarPipeline(settings, database)
            pipeline.screener = FakeTwoStageScreener()

            with patch(
                "daily_radar.pipeline.ArxivCollector", FailedArxivCollector
            ), patch.object(pipeline, "collect_news") as collect_news:
                summaries = pipeline.collect("all")

            self.assertEqual(len(summaries), 1)
            self.assertEqual(summaries[0].kind, "paper")
            self.assertEqual(summaries[0].sources_failed, 1)
            collect_news.assert_not_called()

    def test_publish_reuses_a_successful_news_run_from_today(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            settings = replace(load_settings(), database_path=database.path)
            pipeline = RadarPipeline(settings, database)
            now = datetime.now(timezone.utc)
            database.record_run(
                RunSummary("news", now, now, 25, 4, 4, 5, 0,
                           details=news_details(settings, now))
            )
            paper_summary = RunSummary("paper", now, now, 100, 2, 2, 1, 0)

            with patch.object(
                pipeline, "collect_papers", return_value=paper_summary
            ) as collect_papers, patch.object(
                pipeline, "collect_news"
            ) as collect_news:
                summaries = pipeline.collect("publish")

            self.assertEqual(summaries, [paper_summary])
            collect_papers.assert_called_once_with()
            collect_news.assert_not_called()

    def test_publish_reuses_both_stages_after_a_delivery_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            settings = replace(load_settings(), database_path=database.path)
            pipeline = RadarPipeline(settings, database)
            now = datetime.now(timezone.utc)
            database.record_run(
                RunSummary("news", now, now, 25, 4, 4, 5, 0,
                           details=news_details(settings, now))
            )
            database.record_run(
                RunSummary("paper", now, now, 100, 2, 2, 1, 0,
                           details={"prompt_version": settings.llm.prompt_version,
                                    "paper_date": paper_reference(now, settings.timezone, settings.papers.announcement_lag_days).astimezone(ZoneInfo(settings.timezone)).date().isoformat(),
                                    "paper_collection_version": PAPER_COLLECTION_VERSION})
            )

            with patch.object(
                pipeline, "collect_papers"
            ) as collect_papers, patch.object(
                pipeline, "collect_news"
            ) as collect_news:
                summaries = pipeline.collect("publish")

            self.assertEqual(summaries, [])
            collect_papers.assert_not_called()
            collect_news.assert_not_called()

    def test_publish_rescreens_old_paper_policy_instead_of_reusing_it(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            settings = replace(load_settings(), database_path=database.path)
            pipeline = RadarPipeline(settings, database)
            now = datetime.now(timezone.utc)
            database.record_run(RunSummary(
                "paper", now, now, 100, 2, 2, 1, 0,
                details={"prompt_version": "2026-08-31-v3"},
            ))
            database.record_run(RunSummary(
                "news", now, now, 25, 4, 4, 5, 0,
                details=news_details(settings, now),
            ))
            summary = RunSummary("paper", now, now, 100, 5, 5, 1, 0)
            with patch.object(
                pipeline, "collect_papers", return_value=summary
            ) as collect_papers, patch.object(pipeline, "collect_news") as collect_news:
                summaries = pipeline.collect("publish")
            self.assertEqual(summaries, [summary])
            collect_papers.assert_called_once_with()
            collect_news.assert_not_called()

    def test_publish_on_confirmed_arxiv_closure_reuses_news_and_records_success(self):
        for fixed in (
            datetime(2026, 11, 14, 2, 0, tzinfo=timezone.utc),
            datetime(2026, 11, 15, 2, 0, tzinfo=timezone.utc),
            datetime(2026, 9, 8, 2, 0, tzinfo=timezone.utc),
            datetime(2026, 10, 13, 7, 0, tzinfo=timezone.utc),
            datetime(2026, 11, 12, 7, 0, tzinfo=timezone.utc),
            datetime(2026, 11, 27, 7, 0, tzinfo=timezone.utc),
        ):
            with self.subTest(now=fixed):
                self._assert_closure_publish_reuses_news(fixed)

    def _assert_closure_publish_reuses_news(self, fixed):
        fixed += timedelta(days=2)  # Overnight D delivers the confirmed D-2 closure.
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            settings = replace(load_settings(), database_path=database.path)
            pipeline = RadarPipeline(settings, database)
            pipeline.screener = Mock()
            database.record_run(
                RunSummary("news", fixed, fixed, 25, 4, 4, 5, 0,
                           details=news_details(settings, fixed))
            )

            with patch("daily_radar.pipeline.datetime") as clock, patch(
                "daily_radar.collectors.arxiv.fetch_response"
            ) as fetch, patch.object(pipeline, "collect_news") as collect_news:
                clock.now.return_value = fixed
                summaries = pipeline.collect("publish")
                retry_summaries = pipeline.collect("publish")

            self.assertEqual(len(summaries), 1)
            summary = summaries[0]
            self.assertEqual(summary.kind, "paper")
            self.assertEqual(summary.sources_failed, 0)
            self.assertEqual(summary.fetched, 0)
            self.assertEqual(summary.details["announcement_status"], "not_scheduled")
            self.assertEqual(summary.details["strict_screened"], 0)
            self.assertEqual(retry_summaries, [])
            self.assertEqual(database.stats()["papers"], 0)
            collect_news.assert_not_called()
            fetch.assert_not_called()
            pipeline.screener.ensure_ready.assert_not_called()
            pipeline.screener.screen_papers_two_stage.assert_not_called()


if __name__ == "__main__":
    unittest.main()

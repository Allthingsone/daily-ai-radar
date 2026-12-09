import json
import tempfile
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from daily_radar.cli import main
from daily_radar.config import SourceConfig, load_settings
from daily_radar.db import Database
from daily_radar.mailer import build_daily_message
from daily_radar.models import CollectionResult, RunSummary
from daily_radar.pipeline import RadarPipeline
from daily_radar.sample import build_demo_items
from daily_radar.static_site import build_static_site
from daily_radar.time_windows import NEWS_COLLECTION_VERSION, PAPER_COLLECTION_VERSION, build_period_window


class OvernightDeliveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = Database(self.root / "radar.db")
        self.db.initialize()
        settings = load_settings()
        self.settings = replace(settings, database_path=self.db.path, output_dir=self.root / "export",
                                email=replace(settings.email, username="radar@example.com"))
        self.now = datetime(2026, 12, 9, 16, 10, tzinfo=timezone.utc)  # Dec 10, 00:10 Shanghai
        self.news_start = datetime(2026, 12, 8, 16, tzinfo=timezone.utc)
        self.news_end = datetime(2026, 12, 9, 16, tzinfo=timezone.utc)

    def item(self, kind, when, title):
        item = deepcopy(build_demo_items()[0 if kind == "news" else 4])
        item.title = title
        item.canonical_url += "-" + title
        item.url = item.canonical_url
        item.published_at = when
        item.metadata.update({"demo": False, "published_at_verified": True,
                              "provenance": {"status": "verified-primary"},
                              "paper_collection_version": PAPER_COLLECTION_VERSION})
        item.is_important = True
        return item

    def test_default_windows_are_calendar_days_across_year_and_dst_boundaries(self):
        self.assertEqual(self.settings.papers.announcement_lag_days, 2)
        self.assertEqual(self.settings.news.calendar_lag_days, 1)
        for now, news_day, paper_day in (
            (self.now, "2026-12-09", "2026-12-08"),
            (datetime(2026, 12, 31, 16, 10, tzinfo=timezone.utc), "2026-12-31", "2026-12-30"),
            (datetime(2026, 3, 8, 16, 10, tzinfo=timezone.utc), "2026-03-08", "2026-03-07"),
        ):
            with self.subTest(now=now):
                news = build_period_window("news", "auto", "Asia/Shanghai", 48, now, news_lag_days=1)
                paper = build_period_window("paper", "auto", "Asia/Shanghai", 96, now, paper_lag_days=2)
                self.assertEqual((news.local_date, paper.local_date), (news_day, paper_day))
                for window in (news, paper):
                    self.assertEqual(window.published_before - window.published_since, timedelta(days=1))
                retry = build_period_window("news", "auto", "Asia/Shanghai", 48, now + timedelta(hours=5), news_lag_days=1)
                self.assertEqual(news, retry)

    def test_news_calendar_bounds_are_applied_before_paid_screening(self):
        items = [
            self.item("news", self.news_start - timedelta(microseconds=1), "too-old"),
            self.item("news", self.news_start, "at-start"),
            self.item("news", self.news_end - timedelta(microseconds=1), "before-end"),
            self.item("news", self.news_end, "at-end"),
            self.item("news", self.now, "today"),
        ]
        source = SourceConfig(id="fixture", name="Fixture", url="https://example.com/feed")
        collector = Mock()
        collector.collect.return_value = CollectionResult(source_id=source.id, items=items)
        pipeline = RadarPipeline(self.settings, self.db)
        pipeline.screener = Mock()
        pipeline.screener.screen.side_effect = lambda values, kind: values
        with patch("daily_radar.pipeline.datetime") as clock, \
             patch("daily_radar.pipeline.load_sources", return_value=[source]), \
             patch.object(pipeline, "_news_collector", return_value=collector), \
             patch("daily_radar.pipeline.cluster_news", side_effect=lambda values, threshold: values), \
             patch("daily_radar.pipeline.verify_news_items", side_effect=lambda values, *args: values):
            clock.now.return_value = self.now
            summary = pipeline.collect_news()
        candidates = pipeline.screener.screen.call_args.args[0]
        self.assertEqual({item.title for item in candidates}, {"at-start", "before-end"})
        self.assertEqual(summary.details["news_date"], "2026-12-09")
        self.assertEqual(summary.details["digest_date"], "2026-12-10")
        self.assertEqual(summary.details["published_before"], self.news_end.isoformat())
        self.assertTrue(pipeline._has_successful_run_today("news", self.now + timedelta(hours=3)))

    def test_old_rolling_news_success_cannot_suppress_calendar_collection(self):
        pipeline = RadarPipeline(self.settings, self.db)
        base = {"prompt_version": self.settings.llm.prompt_version, "digest_date": "2026-12-10"}
        for extra in ({}, {"news_date": "2026-12-08", "news_collection_version": NEWS_COLLECTION_VERSION}):
            self.db.record_run(RunSummary("news", self.now, self.now, 1, 1, 1, 1, 0, details={**base, **extra}))
            self.assertFalse(pipeline._has_successful_run_today("news", self.now))
        self.db.record_run(RunSummary("news", self.now, self.now, 1, 1, 1, 1, 0,
            details={**base, "news_date": "2026-12-09", "news_collection_version": NEWS_COLLECTION_VERSION}))
        self.assertTrue(pipeline._has_successful_run_today("news", self.now))
        self.assertFalse(pipeline._has_successful_run_today("news", self.now + timedelta(days=1)))

    def test_mail_site_and_cli_export_share_the_same_days_and_replay_keeps_billing_day(self):
        for item in (
            self.item("news", self.news_start, "news-start"),
            self.item("news", self.news_end - timedelta(seconds=1), "news-end"),
            self.item("news", self.news_end, "news-today-excluded"),
            self.item("news", self.news_start - timedelta(seconds=1), "news-old-excluded"),
            self.item("paper", self.news_start - timedelta(hours=1), "paper-D2"),
            self.item("paper", self.news_start, "paper-D1-excluded"),
        ):
            self.db.upsert_item(item)
        expected_news = {"news-start", "news-end"}
        expected_papers = {"paper-D2"}
        for target, actual in (("", self.now), ("2026-12-10", self.now + timedelta(days=2))):
            with self.subTest(target=target):
                output = self.root / ("site-replay" if target else "site")
                build_static_site(self.settings, output, self.db, now=actual, target_date=target)
                data = json.loads((output / "data/latest.json").read_text())
                self.assertEqual((data["digest_date"], data["news_date"], data["paper_date"]),
                                 ("2026-12-10", "2026-12-09", "2026-12-08"))
                self.assertEqual({item["title"] for item in data["news"]}, expected_news)
                self.assertEqual({item["title"] for item in data["papers_today"]}, expected_papers)
                self.assertEqual(data["llm_usage"]["local_date"], "2026-12-12" if target else "2026-12-10")
                message, result = build_daily_message(self.settings, self.db, now=actual, target_date=target)
                self.assertEqual((result["news"], result["papers"]), (2, 1))
                body = message.get_body(preferencelist=("plain",)).get_content()
                self.assertIn("新闻 2026-12-09", body)
                self.assertIn("公告日期：2026-12-08", body)
                for title in expected_news | expected_papers:
                    self.assertIn(title, body)
                self.assertNotIn("excluded", body)
                self.assertNotIn("excluded", (output / "daily.md").read_text())
        with patch("daily_radar.cli.load_settings", return_value=self.settings), \
             patch("daily_radar.time_windows.datetime", wraps=datetime) as clock:
            clock.now.return_value = self.now
            self.assertEqual(main(["export"]), 0)
        markdown = next(self.settings.output_dir.glob("*.md")).read_text()
        for title in expected_news | expected_papers:
            self.assertIn(title, markdown)
        self.assertNotIn("excluded", markdown)


if __name__ == "__main__":
    unittest.main()

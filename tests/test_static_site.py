import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path

from daily_radar.config import load_settings
from daily_radar.db import Database
from daily_radar.time_windows import PAPER_COLLECTION_VERSION
from daily_radar.eligibility import LLM_SCREENING_RULE_VERSION
from daily_radar.paper_policy import PAPER_CATEGORY_LABELS, PAPER_HEADING
from daily_radar.sample import build_demo_items
from daily_radar.static_site import build_static_site


class StaticSiteTests(unittest.TestCase):
    def test_new_paper_routes_are_visible_and_old_policy_is_excluded(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = Database(root / "radar.db")
            database.initialize()
            settings = load_settings()
            now = datetime(2026, 11, 2, 2, 0, tzinfo=timezone.utc)
            papers = build_demo_items()[4:]
            for paper in papers:
                paper.published_at = now - timedelta(days=2)
                paper.metadata.update({"paper_collection_version": PAPER_COLLECTION_VERSION, "demo": False, "provenance": {"status": "verified-arxiv-api"}})
                database.upsert_item(paper)
            old = deepcopy(papers[0])
            old.canonical_url += "-old-policy"
            old.title = "Old embedding release must not enter the narrowed feed"
            old.category = "embedding-model"
            old.metadata["llm_screening"]["prompt_version"] = "2026-11-02-v5"
            database.upsert_item(old)
            previous = deepcopy(papers[0])
            previous.canonical_url += "-previous-v6"
            previous.title = "Previous v6 decision must be screened again"
            previous.metadata["llm_screening"]["prompt_version"] = "2026-12-07-v6"
            database.upsert_item(previous)
            output = root / "site"
            build_static_site(settings, output, database=database, now=now)
            html = (output / "index.html").read_text(encoding="utf-8")
            for paper in papers:
                self.assertIn(paper.title, html)
                self.assertIn(PAPER_CATEGORY_LABELS[paper.category], html)
                if paper.category == "method-reference":
                    self.assertIn(paper.metadata["transfer_note"], html)
            for label in ("VLA/WAM 相关性", "方法借鉴价值", "泛化研究相关性", "鲁棒性研究相关性", "表征研究相关性", "失败经验学习相关性", "数据效率相关性"):
                self.assertIn(label, html)
            self.assertNotIn(old.title, html)
            self.assertNotIn(previous.title, html)
            self.assertNotIn("自动驾驶 / VLN 论文", html)
            self.assertNotIn("重要 Embedding 模型", html)
            self.assertNotIn("机械臂基准相关性", html)
            payload = json.loads((output / "data" / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(len(payload["papers_today"]), 4)
            self.assertEqual({row["category"] for row in payload["papers_today"]}, {paper.category for paper in papers})
            markdown = (output / "daily.md").read_text(encoding="utf-8")
            for paper in papers:
                self.assertIn(paper.title, markdown)
                if paper.category == "method-reference":
                    self.assertIn("- 可借鉴：" + paper.metadata["transfer_note"], markdown)
            self.assertIn(PAPER_HEADING, markdown)
            self.assertNotIn(old.title, markdown)
            self.assertNotIn(previous.title, markdown)
            rss = ET.parse(output / "feed.xml")
            self.assertEqual({item.findtext("title") for item in rss.findall("./channel/item")}, {paper.title for paper in papers})
            descriptions = {item.findtext("title"): item.findtext("description") for item in rss.findall("./channel/item")}
            for paper in papers:
                if paper.category == "method-reference":
                    self.assertIn("可借鉴：" + paper.metadata["transfer_note"], descriptions[paper.title])

    def test_builds_pages_snapshot_with_strict_today_papers(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = Database(root / "radar.db")
            database.initialize()
            fixed_now = datetime(2026, 8, 29, 1, 30, tzinfo=timezone.utc)
            settings = load_settings()

            demo_items = build_demo_items()
            news = demo_items[0]
            paper_today = demo_items[4]
            paper_old = deepcopy(demo_items[5])
            unverified = demo_items[1]

            for item in (news, paper_today, paper_old, unverified):
                item.metadata["demo"] = False
                item.metadata["paper_collection_version"] = PAPER_COLLECTION_VERSION
            news.published_at = fixed_now - timedelta(days=1, hours=2)
            news.metadata["provenance"] = {
                "status": "verified-primary",
                "domain": "example.com",
                "http_status": 200,
                "method": "source-domain-match",
            }
            news.metadata["llm_screening"] = {
                "selected": True,
                "rule_version": LLM_SCREENING_RULE_VERSION,
                "prompt_version": settings.llm.prompt_version,
            }
            paper_today.published_at = fixed_now - timedelta(days=2, hours=1)
            paper_today.metadata["provenance"] = {
                "status": "verified-primary",
                "domain": "arxiv.org",
                "http_status": 200,
                "method": "arxiv-id-match",
            }
            paper_today.metadata["arxiv_first_submitted_at"] = (
                fixed_now - timedelta(days=2)
            ).isoformat()
            paper_today.metadata["arxiv_version_number"] = 1
            paper_old.published_at = fixed_now - timedelta(days=3)
            paper_old.metadata["provenance"] = {
                "status": "verified-primary",
                "domain": "arxiv.org",
                "http_status": 200,
                "method": "arxiv-id-match",
            }
            unverified.published_at = fixed_now - timedelta(hours=1)
            unverified.metadata["llm_screening"] = {
                "selected": True,
                "rule_version": LLM_SCREENING_RULE_VERSION,
                "prompt_version": settings.llm.prompt_version,
            }

            for item in (news, paper_today, paper_old, unverified):
                database.upsert_item(item)

            output = root / "site"
            paths = build_static_site(
                settings,
                output,
                database=database,
                now=fixed_now,
                site_url="https://example.github.io/daily-ai-radar/",
            )

            self.assertEqual(len(paths), 7)
            self.assertTrue(all(path.exists() for path in paths))
            html = (output / "index.html").read_text(encoding="utf-8")
            self.assertIn(news.title, html)
            self.assertIn(paper_today.title, html)
            self.assertIn(paper_old.title, html)
            self.assertIn("首次提交", html)
            self.assertIn("筛选版本</b> v1", html)
            self.assertNotIn(unverified.title, html)
            self.assertIn('data-today="true"', html)
            self.assertIn('data-today="false"', html)
            self.assertIn("社区热度", html)
            self.assertIn("讨论信号，不代表帖内事实已获官方证实", html)

            payload = json.loads(
                (output / "data" / "latest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(payload["counts"]["news"], 1)
            self.assertEqual(len(payload["papers_today"]), 1)
            self.assertEqual(len(payload["papers_recent"]), 2)
            self.assertEqual(payload["papers_today"][0]["title"], paper_today.title)
            self.assertEqual(payload["source_health"]["total"], 0)

            markdown = (output / "daily.md").read_text(encoding="utf-8")
            self.assertIn(paper_today.title, markdown)
            self.assertNotIn(paper_old.title, markdown)
            rss = ET.parse(output / "feed.xml")
            self.assertEqual(
                rss.findtext("./channel/link"),
                "https://example.github.io/daily-ai-radar/",
            )
            self.assertEqual(
                rss.findtext("./channel/lastBuildDate"),
                "Sat, 29 Aug 2026 01:30:00 GMT",
            )


if __name__ == "__main__":
    unittest.main()

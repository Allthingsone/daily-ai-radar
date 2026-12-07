import html
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from daily_radar.config import load_settings
from daily_radar.db import Database
from daily_radar.time_windows import PAPER_COLLECTION_VERSION
from daily_radar.mailer import send_daily_email
from daily_radar.paper_policy import PAPER_HEADING
from daily_radar.sample import build_demo_items


class FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout, context):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.login_args = None
        self.message = None
        self.__class__.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def login(self, username, password):
        self.login_args = (username, password)

    def send_message(self, message):
        self.message = message


class MailerTests(unittest.TestCase):
    def test_same_163_account_can_send_to_itself(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Database(Path(directory) / "radar.db")
            database.initialize()
            now = datetime(2026, 8, 29, 1, 0, tzinfo=timezone.utc)
            news, paper, reference = build_demo_items()[0], build_demo_items()[4], build_demo_items()[6]
            reference.metadata["transfer_note"] = "借鉴失败片段的<状态—动作>监督；迁移到 VLA 尚待验证。"
            for item in (news, paper, reference):
                item.metadata["demo"] = False
                item.metadata["paper_collection_version"] = PAPER_COLLECTION_VERSION
                item.metadata["provenance"] = {"status": "verified-primary"}
                item.published_at = now - timedelta(days=1) if item.kind == "paper" else now
                item.is_important = True
                database.upsert_item(item)

            settings = load_settings()
            settings = replace(
                settings,
                email=replace(
                    settings.email,
                    username="radar@example.com",
                    auth_code="smtp-auth-code",
                    recipient="radar@example.com",
                ),
            )
            FakeSMTP.instances.clear()
            result = send_daily_email(
                settings,
                database,
                site_url="https://example.github.io/daily-ai-radar/",
                now=now,
                smtp_factory=FakeSMTP,
            )

            smtp = FakeSMTP.instances[0]
            self.assertEqual(smtp.host, "smtp.163.com")
            self.assertEqual(smtp.login_args, ("radar@example.com", "smtp-auth-code"))
            self.assertEqual(smtp.message["To"], "radar@example.com")
            self.assertEqual(result["news"], 1)
            self.assertEqual(result["papers"], 2)
            for content_type in ("plain", "html"):
                body = smtp.message.get_body(preferencelist=(content_type,)).get_content()
                self.assertIn(PAPER_HEADING, body)
                self.assertIn("方法参考", body)
                note = reference.metadata["transfer_note"]
                self.assertIn(html.escape(note) if content_type == "html" else note, body)
                self.assertNotIn("重要 Embedding 模型", body)
                self.assertNotIn("机械臂 Benchmark 论文", body)
            self.assertNotIn("smtp-auth-code", smtp.message.as_string())


if __name__ == "__main__":
    unittest.main()

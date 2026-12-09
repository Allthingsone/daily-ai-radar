"""Read saved usage/checkpoint metadata without collecting or calling a model."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo

from daily_radar.config import load_settings
from daily_radar.db import Database


class ReadOnlyDatabase(Database):
    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        finally:
            connection.close()


def main():
    settings = load_settings()
    if not settings.database_path.is_file():
        print(json.dumps({"state": "missing"}))
        return
    database = ReadOnlyDatabase(settings.database_path)
    day = datetime.now(ZoneInfo(settings.timezone)).date().isoformat()
    # Do not initialize, migrate, update usage, or save another cache here.
    with database.connect() as connection:
        checkpoints = connection.execute("SELECT COUNT(*) FROM screening_cache").fetchone()[0]
        drafts = connection.execute("SELECT COUNT(*) FROM screening_drafts").fetchone()[0]
    last_calls = [
        {key: row[key] for key in (
            "id", "occurred_at", "local_date", "purpose", "request_items",
            "total_tokens", "estimated_cost_usd", "status", "error",
        )}
        for row in database.recent_llm_usage(5)
    ]
    print(json.dumps({
        "usage": database.llm_usage_summary(day),
        "stages": database.llm_usage_breakdown(day),
        "validated_checkpoints_all_dates": checkpoints,
        "unfinished_drafts": drafts,
        "last_calls": last_calls,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()

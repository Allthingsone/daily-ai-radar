from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable
from zoneinfo import ZoneInfo

from .config import Settings, load_settings
from .archives import add_archive_links, build_archive, restore_published_site
from .db import Database
from .exporter import export_all
from .llm import (
    DeepSeekScreener,
    LLMBudgetExceeded,
    LLMConfigurationError,
    LLMRequestError,
    LLMResponseError,
    LLMUsageUnavailable,
)
from .pipeline import RadarPipeline
from .mailer import EmailConfigurationError, send_daily_email
from .sample import seed_demo
from .static_site import build_static_site
from .time_windows import PAPER_COLLECTION_VERSION, build_period_window
from .usage_snapshot import restore_usage_snapshot
from .verification import audit_database


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="daily-radar",
        description="每日 AI 新闻与 VLA/WAM 泛化、鲁棒性及方法参考论文雷达",
    )
    parser.add_argument(
        "--config", default="", help="配置文件路径，默认 config/settings.yaml"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="初始化 SQLite 数据库")

    collect = subparsers.add_parser("collect", help="运行真实网络采集")
    collect.add_argument(
        "--kind", choices=("news", "paper", "all", "publish"), default="all"
    )
    collect.add_argument("--date", default="", help="补跑的日报日期 YYYY-MM-DD；论文取配置的公告日期（默认前天），费用按实际调用日计入")

    seed = subparsers.add_parser("seed-demo", help="写入隔离的离线演示数据库")
    seed.add_argument(
        "--database", default="", help="默认写入 data/demo_radar.db，不污染主库"
    )
    subparsers.add_parser("purge-demo", help="从主库删除旧版本遗留的 DEMO 条目")

    verify = subparsers.add_parser("verify", help="重新验证已保存条目的链接和来源域名")
    verify.add_argument("--kind", choices=("news", "paper", "all"), default="all")
    verify.add_argument("--limit", type=int, default=500)
    export = subparsers.add_parser("export", help="导出 JSON、Markdown 和 RSS")
    export.add_argument(
        "--news-period",
        choices=("auto", "today", "recent", "all"),
        default="auto",
        help="新闻导出范围，默认按配置的日历日期（昨天）",
    )
    export.add_argument(
        "--paper-period",
        choices=("today", "recent", "all"),
        default="today",
        help="论文导出范围，默认仅配置的公告日期（前天）",
    )
    build_site = subparsers.add_parser(
        "build-site", help="生成可直接发布到 GitHub Pages 的只读静态站点"
    )
    build_site.add_argument("--output", default="site", help="站点输出目录")
    build_site.add_argument("--date", default="", help="生成指定日期的独立归档，保留最新首页")
    build_site.add_argument(
        "--site-url", default="", help="部署后的站点根 URL，用于 RSS 频道链接"
    )
    subparsers.add_parser("status", help="查看数据库统计和最近任务")

    send_email = subparsers.add_parser(
        "send-email", help="通过 163 SMTP 发送当天精选日报"
    )
    send_email.add_argument(
        "--site-url", default="", help="邮件中的 GitHub Pages 完整链接"
    )
    send_email.add_argument("--date", default="", help="补发指定日期的日报")
    restore_site = subparsers.add_parser("restore-site", help="部署前保留已发布的历史归档")
    restore_site.add_argument("--url", required=True)
    restore_site.add_argument("--output", default="site")
    restore_site.add_argument("--include-root", action="store_true", help="历史补跑时同时保留原首页")
    restore_usage = subparsers.add_parser(
        "restore-usage", help="从现有 Pages 快照恢复当天 DeepSeek 用量"
    )
    restore_usage.add_argument("--url", required=True, help="latest.json 的 HTTPS URL")
    subparsers.add_parser(
        "validate-prompts", help="离线检查 Prompt 文件、占位符并输出版本与哈希"
    )

    serve = subparsers.add_parser("serve", help="启动可视化 Dashboard")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    return parser


def _print_run(summary: object) -> None:
    print(
        f"[{summary.kind}] fetched={summary.fetched} accepted={summary.accepted} "
        f"important={summary.important} sources_ok={summary.sources_ok} "
        f"sources_failed={summary.sources_failed}"
    )
    for error in summary.errors:
        print(f"  warning: {error}")
    if summary.details:
        print(
            "  stages: "
            + ", ".join(
                f"{key}={value}" for key, value in summary.details.items()
            )
        )


def _llm_usage_payload(settings: Settings, database: Database) -> dict:
    local_date = (
        datetime.now(timezone.utc)
        .astimezone(ZoneInfo(settings.timezone))
        .date()
        .isoformat()
    )
    usage = database.llm_usage_summary(local_date)
    usage["stages"] = database.llm_usage_breakdown(local_date)
    usage.update(
        {
            "model": settings.llm.model,
            "thinking": "enabled" if settings.llm.thinking_enabled else "disabled",
            "reasoning_effort": settings.llm.reasoning_effort,
            "paper_triage_thinking": "disabled",
            "daily_token_limit": settings.llm.daily_token_limit,
            "daily_cost_limit_usd": settings.llm.daily_cost_limit_usd,
            "prompt_version": settings.llm.prompt_version,
        }
    )
    return usage


def _print_llm_usage(settings: Settings, database: Database, *, stream=None) -> None:
    usage = _llm_usage_payload(settings, database)
    print(
        f"[deepseek] model={usage['model']} thinking=max "
        f"calls={usage['calls']} tokens={usage['total_tokens']}/"
        f"{usage['daily_token_limit']} "
        f"estimated_cost=${usage['estimated_cost_usd']:.6f}/"
        f"${usage['daily_cost_limit_usd']:.2f}",
        file=stream or sys.stdout,
    )


def main(argv: Iterable[str] = None) -> int:
    args = _parser().parse_args(list(argv) if argv is not None else None)
    settings = load_settings(args.config)
    database = Database(settings.database_path)

    if args.command == "init":
        database.initialize()
        print(f"Database initialized: {settings.database_path}")
        return 0
    if args.command == "seed-demo":
        demo_path = (
            Path(args.database).expanduser().resolve()
            if args.database
            else settings.database_path.with_name("demo_radar.db")
        )
        demo_database = Database(demo_path)
        count = seed_demo(demo_database)
        print(f"Seeded {count} demo items into isolated database {demo_path}")
        return 0
    if args.command == "purge-demo":
        database.initialize()
        count = database.purge_demo()
        print(f"Removed {count} demo items from {settings.database_path}")
        return 0
    if args.command == "verify":
        database.initialize()
        result = audit_database(database, settings, args.kind, args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 1 if result["unverified"] or result["unknown_source"] else 0
    if args.command == "collect":
        try:
            summaries = RadarPipeline(settings, database).collect(args.kind, target_date=args.date)
        except (
            LLMConfigurationError,
            LLMBudgetExceeded,
            LLMRequestError,
            LLMResponseError,
            LLMUsageUnavailable,
            ValueError,
        ) as exc:
            print(f"DeepSeek screening stopped: {exc}", file=sys.stderr)
            _print_llm_usage(settings, database, stream=sys.stderr)
            if isinstance(exc, LLMBudgetExceeded) and os.environ.get("GITHUB_OUTPUT"):
                # A budget failure cannot recover through another automatic
                # run on the same billing day. Preserve the failure, and let
                # the workflow save a separate stop marker (not a receipt).
                with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                    output.write("budget_exhausted=true\n")
            return 2
        for summary in summaries:
            _print_run(summary)
        _print_llm_usage(settings, database)
        if any(
            summary.kind == "paper" and summary.sources_failed
            for summary in summaries
        ):
            return 1
        return 1 if summaries and all(summary.sources_ok == 0 for summary in summaries) else 0
    if args.command == "export":
        database.initialize()
        news_window = build_period_window(
            "news",
            args.news_period,
            settings.timezone,
            settings.news.lookback_hours,
            news_lag_days=settings.news.calendar_lag_days,
        )
        paper_window = build_period_window(
            "paper",
            args.paper_period,
            settings.timezone,
            settings.papers.lookback_hours,
            paper_lag_days=settings.papers.announcement_lag_days,
        )
        paths = export_all(
            database,
            settings.output_dir,
            {
                "news": news_window.published_since,
                "paper": paper_window.published_since,
            },
            prompt_version=settings.llm.prompt_version,
            published_before_by_kind={"news": news_window.published_before, "paper": paper_window.published_before},
            paper_collection_version=PAPER_COLLECTION_VERSION if paper_window.period == "today" else "",
        )
        print(
            f"Export scope: news={news_window.label}, paper={paper_window.label}"
        )
        for path in paths:
            print(path)
        return 0
    if args.command == "build-site":
        output_dir = Path(args.output).expanduser().resolve()
        if args.date:
            paths = build_archive(settings, output_dir, database, args.site_url, args.date)
        else:
            paths = build_static_site(settings, output_dir, database=database, site_url=args.site_url)
            add_archive_links(output_dir)
        print(f"GitHub Pages snapshot: {output_dir}")
        for path in paths:
            print(path)
        return 0
    if args.command == "status":
        database.initialize()
        print(
            json.dumps(
                {
                    "stats": database.stats(),
                    "verified_stats": database.stats(verified_only=True),
                    "feed_stats": database.stats(
                        verified_only=True,
                        eligible_only=True,
                        prompt_version=settings.llm.prompt_version,
                    ),
                    "sources": database.recent_source_checks(),
                    "runs": database.recent_runs(),
                    "llm_usage": _llm_usage_payload(settings, database),
                    "llm_calls": database.recent_llm_usage(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "send-email":
        database.initialize()
        try:
            result = send_daily_email(
                settings, database,
                site_url=(args.site_url.rstrip("/") + f"/archive/{args.date}/" if args.date else args.site_url),
                target_date=args.date,
            )
        except EmailConfigurationError as exc:
            print(f"Email configuration error: {exc}", file=sys.stderr)
            return 2
        print(
            f"Email sent: date={result['digest_date']} news={result['news']} papers={result['papers']} usage_date={result['usage_date']}"
        )
        return 0
    if args.command == "restore-site":
        count = restore_published_site(settings, args.url, Path(args.output), args.include_root)
        print(f"Preserved {count} published archive(s); include_root={args.include_root}")
        return 0
    if args.command == "restore-usage":
        database.initialize()
        result = restore_usage_snapshot(database, settings, args.url)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "validate-prompts":
        screener = DeepSeekScreener(
            settings.llm, database, settings.timezone
        )
        try:
            manifest = screener.prompt_manifest()
        except LLMConfigurationError as exc:
            print(f"Prompt validation error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    if args.command == "serve":
        try:
            import uvicorn
        except ImportError:
            print("uvicorn 未安装，请先执行 pip install -e .", file=sys.stderr)
            return 2
        from .web.app import create_app

        uvicorn.run(
            create_app(args.config),
            host=args.host,
            port=args.port,
            reload=args.reload,
        )
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from typing import List
from zoneinfo import ZoneInfo

from .collectors import (
    ArxivCollector,
    CSDNHotCollector,
    HackerNewsCollector,
    JuejinHotCollector,
    RSSCollector,
    WordPressCollector,
)
from .config import Settings, SourceConfig, load_sources
from .db import Database
from .llm import DeepSeekScreener
from .models import CollectionResult, RadarItem, RunSummary
from .processing.dedup import cluster_news, deduplicate_exact
from .time_windows import NEWS_COLLECTION_VERSION, PAPER_COLLECTION_VERSION, build_period_window, digest_reference, paper_reference
from .verification import arxiv_api_verification, verify_news_items


class RadarPipeline:
    def __init__(self, settings: Settings, database: Database = None) -> None:
        self.settings = settings
        self.database = database or Database(settings.database_path)
        self.database.initialize()
        self.screener = DeepSeekScreener(
            settings.llm, self.database, settings.timezone
        )

    def _has_successful_run_today(self, kind: str, now: datetime) -> bool:
        local_now = now.astimezone(ZoneInfo(self.settings.timezone))
        local_start = local_now.replace(hour=0, minute=0, second=0, microsecond=0)
        local_end = local_start + timedelta(days=1)
        batch_date = ""
        news_date = ""
        if kind == "paper":
            batch_time = paper_reference(now, self.settings.timezone, self.settings.papers.announcement_lag_days)
            batch_date = batch_time.astimezone(ZoneInfo(self.settings.timezone)).date().isoformat()
        elif kind == "news" and self.settings.news.calendar_lag_days is not None:
            news_date = build_period_window(
                "news", "auto", self.settings.timezone, self.settings.news.lookback_hours, now,
                news_lag_days=self.settings.news.calendar_lag_days,
            ).local_date
        return self.database.has_successful_run(
            kind,
            local_start.astimezone(timezone.utc),
            local_end.astimezone(timezone.utc),
            prompt_version=self.settings.llm.prompt_version,
            digest_date=local_now.date().isoformat(),
            paper_date=batch_date,
            paper_collection_version=PAPER_COLLECTION_VERSION if kind == "paper" else "",
            news_date=news_date,
            news_collection_version=NEWS_COLLECTION_VERSION if news_date else "",
        )

    def _news_collector(self, source: SourceConfig):
        if source.adapter == "hackernews":
            return HackerNewsCollector(source, self.settings.network)
        if source.adapter == "csdn-hot":
            return CSDNHotCollector(source, self.settings.network)
        if source.adapter == "juejin-hot":
            return JuejinHotCollector(source, self.settings.network)
        if source.adapter == "wordpress":
            return WordPressCollector(source, self.settings.network)
        if source.adapter != "rss":
            raise ValueError(f"Unsupported source adapter: {source.adapter}")
        return RSSCollector(source, self.settings.network)

    def collect_news(self) -> RunSummary:
        self.screener.ensure_ready()
        started = datetime.now(timezone.utc)
        sources = load_sources(self.settings.sources_path)
        source_map = {source.id: source for source in sources}
        results: List[CollectionResult] = []
        workers = min(6, max(1, len(sources)))
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {
                executor.submit(self._news_collector(source).collect): source
                for source in sources
            }
            for future in as_completed(futures):
                results.append(future.result())

        # Some publishers reset concurrent feed connections sporadically.
        # Retry only failed sources once more, sequentially, before declaring
        # the source unhealthy for this run.
        recovered: List[CollectionResult] = []
        for result in results:
            if not result.error:
                recovered.append(result)
                continue
            source = source_map[result.source_id]
            retry_result = self._news_collector(source).collect()
            recovered.append(retry_result)
        results = recovered

        errors = [f"{result.source_id}: {result.error}" for result in results if result.error]
        raw_items = [item for result in results for item in result.items]
        window = build_period_window(
            "news", "auto", self.settings.timezone, self.settings.news.lookback_hours, started,
            news_lag_days=self.settings.news.calendar_lag_days,
        )
        cutoff = window.published_since
        future_limit = window.published_before or started + timedelta(hours=2)
        recent = [
            item
            for item in raw_items
            if bool(item.metadata.get("published_at_verified"))
            and cutoff <= item.published_at < future_limit
        ]
        merged = cluster_news(
            deduplicate_exact(recent), self.settings.news.cluster_similarity
        )
        # Verify every recent clustered candidate before sending its public
        # title/summary to DeepSeek. Keyword scores no longer decide selection.
        verified = verify_news_items(merged, source_map, self.settings.network)
        screened = self.screener.screen(verified, "news")
        accepted = [
            item for item in screened
            if bool(item.metadata.get("llm_screening", {}).get("selected"))
        ]
        local_today = started.astimezone(ZoneInfo(self.settings.timezone)).date()
        ranked = sorted(
            accepted,
            key=lambda item: (
                item.published_at.astimezone(
                    ZoneInfo(self.settings.timezone)
                ).date().isoformat() == window.local_date,
                item.score,
            ),
            reverse=True,
        )
        important = ranked[: self.settings.news.max_important]
        important_ids = {id(item) for item in important}
        for item in screened:
            item.is_important = id(item) in important_ids
            item.id = self.database.upsert_item(item)

        finished = datetime.now(timezone.utc)
        summary = RunSummary(
            kind="news",
            started_at=started,
            finished_at=finished,
            fetched=len(raw_items),
            accepted=len(accepted),
            important=sum(item.is_important for item in accepted),
            sources_ok=sum(not result.error for result in results),
            sources_failed=sum(bool(result.error) for result in results),
            errors=errors,
            details={
                "prompt_version": self.settings.llm.prompt_version,
                "digest_date": local_today.isoformat(),
                "news_date": window.local_date,
                "news_collection_version": NEWS_COLLECTION_VERSION if self.settings.news.calendar_lag_days is not None else "rolling-news-v1",
                "published_since": cutoff.isoformat(),
                "published_before": future_limit.isoformat(),
                "raw_items": len(raw_items),
                "within_time_window": len(recent),
                "clustered_candidates": len(merged),
                "verified_candidates": len(verified),
                "llm_screened": len(screened),
                "accepted": len(accepted),
            },
        )
        summary.run_id = self.database.record_run(summary)
        self.database.record_source_checks(summary.run_id, results)
        return summary

    def collect_papers(self, target_date: str = "") -> RunSummary:
        started = datetime.now(timezone.utc)
        digest_time = digest_reference(target_date, self.settings.timezone, started)
        content_time = paper_reference(digest_time, self.settings.timezone, self.settings.papers.announcement_lag_days)
        collector = ArxivCollector(
            self.settings.papers,
            self.settings.network,
            timezone_name=self.settings.timezone,
        )
        published_since, published_before = collector.daily_window(content_time)
        result = collector.collect(now=content_time)
        errors = [f"arxiv: {result.error}"] if result.error else []
        today_new = [
            item
            for item in result.items
            if bool(item.metadata.get("published_at_verified"))
            and bool(item.metadata.get("is_new_submission"))
            and published_since <= item.published_at < published_before
        ]
        verified: List[RadarItem] = []
        for item in deduplicate_exact(today_new):
            provenance = arxiv_api_verification(
                item, result.final_url or result.source_url
            )
            item.metadata["provenance"] = {
                "status": provenance.status,
                "checked_at": provenance.checked_at,
                "original_url": provenance.original_url,
                "final_url": provenance.final_url,
                "http_status": provenance.http_status,
                "domain": provenance.domain,
                "domain_match": provenance.domain_match,
                "source_tier": provenance.source_tier,
                "method": provenance.method,
                "reason": provenance.reason,
            }
            item.metadata["source_record_url"] = item.canonical_url
            if not provenance.usable:
                continue
            item.metadata["paper_collection_version"] = PAPER_COLLECTION_VERSION
            verified.append(item)
        if not result.error and len(verified) != len(deduplicate_exact(result.items)):
            result.error = "arXiv batch contains unverified records or records outside the target announcement day"
            errors.append(f"arxiv: {result.error}")
        # Every verified new paper reaches a compact, high-recall V4-Pro
        # triage.  Only plausible candidates consume full-abstract Thinking-max
        # screening; budget exhaustion aborts rather than publishing a partial
        # daily set.
        if verified and not result.error:
            self.screener.ensure_ready()
            screened = self.screener.screen_papers_two_stage(verified)
        else:
            screened = []
        accepted = [
            item for item in screened
            if bool(item.metadata.get("llm_screening", {}).get("selected"))
        ]
        local_today = content_time.astimezone(ZoneInfo(self.settings.timezone)).date()
        ranked = sorted(
            accepted,
            key=lambda item: (
                item.published_at.astimezone(
                    ZoneInfo(self.settings.timezone)
                ).date()
                == local_today,
                item.score,
            ),
            reverse=True,
        )
        important = ranked[: self.settings.papers.max_important]
        important_ids = {id(item) for item in important}
        for item in screened:
            item.is_important = id(item) in important_ids
            item.id = self.database.upsert_item(item)

        finished = datetime.now(timezone.utc)
        summary = RunSummary(
            kind="paper",
            started_at=started,
            finished_at=finished,
            fetched=len(result.items),
            accepted=len(accepted),
            important=len(important),
            sources_ok=0 if result.error else 1,
            sources_failed=1 if result.error else 0,
            errors=errors,
            details={
                **result.details,
                "prompt_version": self.settings.llm.prompt_version,
                "digest_date": digest_time.astimezone(ZoneInfo(self.settings.timezone)).date().isoformat(),
                "paper_date": local_today.isoformat(),
                "paper_collection_version": PAPER_COLLECTION_VERSION,
                "paper_status": ("unavailable" if result.error else
                                 "not_scheduled" if result.details.get("announcement_status") == "not_scheduled" else
                                 "no_new_submissions" if not verified else
                                 "no_matches" if not accepted else "available"),
                "daily_query_items": len(result.items),
                "verified_new_submissions": len(verified),
                "triage_candidates": sum(
                    bool(item.metadata.get("paper_triage", {}).get("candidate"))
                    for item in screened
                ),
                "triage_rejected": sum(
                    not bool(item.metadata.get("paper_triage", {}).get("candidate"))
                    for item in screened
                ),
                "strict_screened": sum(
                    bool(item.metadata.get("paper_triage", {}).get("candidate"))
                    for item in screened
                ),
                "accepted": len(accepted),
                "page_size": self.settings.papers.page_size,
            },
        )
        summary.run_id = self.database.record_run(summary)
        self.database.record_source_checks(summary.run_id, [result])
        return summary

    def collect(self, kind: str = "all", target_date: str = "") -> List[RunSummary]:
        if target_date:
            reference = digest_reference(target_date, self.settings.timezone)
            if kind not in {"paper", "publish"}:
                raise ValueError("dated replay requires --kind paper or publish")
            # Historical RSS cannot be reconstructed honestly from today's
            # feeds. Require the already completed news snapshot before any
            # paid paper calls; never replace it with today's news.
            if kind == "publish" and not self._has_successful_run_today("news", reference):
                raise ValueError(f"No completed news snapshot for {target_date}; restore that day's state first")
            if self._has_successful_run_today("paper", reference):
                return []
            return [self.collect_papers(target_date)]
        if kind == "news":
            return [self.collect_news()]
        if kind == "paper":
            return [self.collect_papers()]
        if kind == "all":
            # Confirm the previous announcement batch before spending news tokens.
            paper = self.collect_papers()
            if paper.sources_failed:
                return [paper]
            return [paper, self.collect_news()]
        if kind == "publish":
            # The externally scheduled news phase finishes first. Reuse its same-day
            # database state so the final phase only has to screen papers.
            # Successful paper state is reusable too when email or Pages
            # deployment failed after collection and a watchdog retries.
            # A changed prompt version must re-screen instead of reusing
            # decisions that the current feed's version filter would hide.
            started = datetime.now(timezone.utc)
            summaries: List[RunSummary] = []
            if not self._has_successful_run_today("paper", started):
                paper = self.collect_papers()
                summaries.append(paper)
                if paper.sources_failed:
                    return summaries
            if not self._has_successful_run_today("news", started):
                summaries.append(self.collect_news())
            return summaries
        raise ValueError("kind must be news, paper, all, or publish")

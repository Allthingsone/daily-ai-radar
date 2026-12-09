"""Opt-in, date-bounded recovery of the interrupted Dec 9 digest.

The old runner stopped during batch 034 before pre-request accounting existed.
Reconstruct that exact pending batch from immutable v1 inputs and cached v7
decisions, reserve its maximum possible usage, then resume with the new filter.
"""
import json
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from daily_radar.cli import main as radar_main
from daily_radar.config import DEFAULT_CONFIG_PATH, load_settings
from daily_radar.llm import DeepSeekScreener, LLMConfigurationError, LLMBudgetExceeded, estimate_deepseek_cost
from daily_radar.pipeline import RadarPipeline

DAY = "2026-12-09"
MARKER = "runner-timeout:48257568942:batch034"
INTERRUPTED_AT = datetime(2026, 12, 9, 9, 5, 14, tzinfo=timezone.utc)


def require_recovery_day():
    if datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat() != DAY:
        raise LLMConfigurationError("The one-time Dec 9 recovery cannot reset usage on another date")


def configure():
    require_recovery_day()
    if (os.environ.get("EVENT_NAME") != "workflow_dispatch" or os.environ.get("FORCE_RUN") != "true"
            or os.environ.get("PHASE") != "publish" or os.environ.get("TARGET_DATE")):
        raise LLMConfigurationError("Recovery requires a forced manual current-day publish")
    settings = load_settings()
    if (settings.llm.daily_token_limit, settings.llm.daily_cost_limit_usd) != (4_000_000, 4.0):
        raise LLMConfigurationError("Recovery requires the explicitly approved cumulative 4M / USD 4 ceiling")
    raw = yaml.safe_load(DEFAULT_CONFIG_PATH.read_text())
    raw["papers"]["announcement_lag_days"] = 1
    raw["news"]["calendar_lag_days"] = None
    destination = Path(os.environ["RUNNER_TEMP"]) / "daily-radar-dec9-recovery.yaml"
    destination.write_text(yaml.safe_dump(raw, allow_unicode=True))
    with open(os.environ["GITHUB_ENV"], "a") as output:
        output.write(f"DAILY_RADAR_CONFIG={destination}\n")
    print("One-time recovery: digest 2026-12-09, papers 2026-12-08, original saved news; scheduled config unchanged.")


def reconstruct_batch(screener, papers, *, expected_total=1679, expected_initial=332,
                      expected_candidates=277, expected_completed=198):
    if len(papers) != expected_total:
        raise LLMConfigurationError("Original verified announcement batch size changed; refusing to guess usage")
    candidates = []
    initial = 0
    for item in papers:
        decision = screener.database.screening_checkpoint(screener._checkpoint_key(item, "paper-triage"))
        if decision is None:
            raise LLMConfigurationError("Original triage checkpoint missing; no paid recovery attempted")
        if not decision["candidate"]:
            continue
        initial += 1
        key = screener._checkpoint_key(item, "paper")
        complete = screener.database.screening_checkpoint(key)
        if screener.database.screening_draft(key) is not None:
            raise LLMConfigurationError("Unexpected unfinished legacy draft")
        if complete is None and len(item.summary) > screener.settings.paper_triage_abstract_chars:
            full = screener.database.screening_checkpoint(screener._checkpoint_key(
                item, "paper-triage", abstract_chars=max(8000, screener.settings.paper_triage_abstract_chars)))
            if full is None:
                raise LLMConfigurationError("Original full-abstract checkpoint missing")
            if not full["candidate"]:
                continue
        candidates.append(item)
    if (initial, len(candidates)) != (expected_initial, expected_candidates):
        raise LLMConfigurationError("Original candidate set changed")
    flags = [screener.database.screening_checkpoint(screener._checkpoint_key(item, "paper")) is not None for item in candidates]
    if flags != [True] * expected_completed + [False] * (expected_candidates - expected_completed):
        raise LLMConfigurationError("Saved strict decisions do not match the interrupted batch boundary")
    size = screener.settings.paper_batch_size
    if expected_completed % size:
        raise LLMConfigurationError("Interrupted batch boundary is not aligned")
    return candidates[expected_completed:expected_completed + size], f"{expected_completed // size + 1:03d}"


def reserve_interrupted_call(screener, papers):
    with screener.database.connect() as connection:
        if connection.execute("SELECT 1 FROM llm_usage WHERE response_id = ?", (MARKER,)).fetchone():
            print("Interrupted-call reservation already saved; not counted twice.", flush=True)
            return
    used = screener.database.llm_usage_summary(DAY)
    last = screener.database.recent_llm_usage(1)[0]
    if (used["calls"], used["total_tokens"], used["estimated_cost_usd"]) != (114, 1563080, 2.812666):
        raise LLMConfigurationError("Saved ledger differs from the inspected timeout ledger")
    if last["purpose"] != "screen-paper-evidence-033e3-attempt-1" or last["status"] != "success":
        raise LLMConfigurationError("Unexpected final recorded request")
    legacy = DeepSeekScreener(replace(screener.settings, daily_token_limit=3_000_000,
        daily_cost_limit_usd=3.0, paper_scope_gate_enabled=False), screener.database, screener.timezone_name)
    batch, label = reconstruct_batch(legacy, papers)
    if label != "034" or len(batch) != 6:
        raise LLMConfigurationError("Could not reconstruct original batch 034")
    prompt = legacy._build_prompt(batch, [f"p034-{index:03d}" for index in range(6)], "paper")
    messages = [{"role": "system", "content": legacy.settings.system_prompt_path.read_text().strip()},
                {"role": "user", "content": prompt}]
    prompt_tokens = legacy._estimated_prompt_tokens(messages)
    maximum = legacy._budgeted_max_output(messages, INTERRUPTED_AT)
    cost = estimate_deepseek_cost(at=INTERRUPTED_AT, cache_hit_tokens=0,
                                 cache_miss_tokens=prompt_tokens, completion_tokens=maximum)
    screener.database.record_llm_usage({
        "occurred_at": INTERRUPTED_AT.isoformat(), "local_date": DAY, "provider": "deepseek",
        "model": legacy.settings.model, "purpose": "screen-paper-batch-034-timeout-reservation",
        "request_items": 6, "prompt_tokens": prompt_tokens, "cache_miss_tokens": prompt_tokens,
        "completion_tokens": maximum, "total_tokens": prompt_tokens + maximum,
        "estimated_cost_usd": cost, "pricing_tier": "peak", "response_id": MARKER,
        "prompt_version": legacy.settings.prompt_version, "prompt_sha256": legacy._prompt_sha256("paper"),
        "status": "failed", "error": "Runner timeout: provider usage unavailable; conservative reservation reconstructed from cached v7 decisions and the original v1 batch, not confirmed billed usage",
    })
    print(json.dumps({"interrupted_call_reserved_usd": cost, "reserved_tokens": prompt_tokens + maximum,
                      "usage_after_reservation": screener.database.llm_usage_summary(DAY)}), flush=True)


def collect():
    require_recovery_day()
    settings = load_settings()
    if (settings.papers.announcement_lag_days, settings.news.calendar_lag_days,
        settings.llm.daily_token_limit, settings.llm.daily_cost_limit_usd) != (1, None, 4_000_000, 4.0):
        raise LLMConfigurationError("Original content policy and approved budget were not applied")
    if not RadarPipeline(settings)._has_successful_run_today("news", datetime.now(timezone.utc)):
        raise LLMConfigurationError("Original completed news snapshot missing; refusing to recollect news")
    original_screen = DeepSeekScreener.screen_papers_two_stage
    original_invoke = DeepSeekScreener._invoke
    def resumed_screen(self, items):
        papers = list(items)
        reserve_interrupted_call(self, papers)
        return original_screen(self, papers)
    def bounded_invoke(self, *args, **kwargs):
        if datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat() != DAY:
            raise LLMBudgetExceeded("Recovery crossed its approved billing date; no new request sent")
        return original_invoke(self, *args, **kwargs)
    DeepSeekScreener.screen_papers_two_stage = resumed_screen
    DeepSeekScreener._invoke = bounded_invoke
    try:
        result = radar_main(["collect", "--kind", "publish"])
        require_recovery_day()
        return result
    finally:
        DeepSeekScreener.screen_papers_two_stage = original_screen
        DeepSeekScreener._invoke = original_invoke


if __name__ == "__main__":
    if sys.argv[1:] == ["configure"]:
        configure()
    elif sys.argv[1:] == ["collect"]:
        raise SystemExit(collect())
    else:
        raise SystemExit("Use configure or collect")

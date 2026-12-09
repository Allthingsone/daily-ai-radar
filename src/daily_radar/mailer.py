from __future__ import annotations

import html
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr, parseaddr
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from .config import Settings
from .db import Database
from .paper_policy import PAPER_CATEGORY_LABELS, PAPER_HEADING
from .time_windows import PAPER_COLLECTION_VERSION, build_period_window, digest_end, digest_reference, news_snapshot_reference, paper_batch_info


class EmailConfigurationError(RuntimeError):
    pass


def _validated_address(value: str, label: str) -> str:
    if "\r" in value or "\n" in value:
        raise EmailConfigurationError(f"{label} contains an invalid newline")
    _, address = parseaddr(value)
    if not address or "@" not in address:
        raise EmailConfigurationError(f"{label} is missing or invalid")
    return address


def _selected_items(
    database: Database, settings: Settings, now: datetime
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    paper_window = build_period_window(
        "paper", "today", settings.timezone, settings.papers.lookback_hours, now,
        paper_lag_days=settings.papers.announcement_lag_days,
    )
    news_window = build_period_window(
        "news", "auto", settings.timezone,
        24 if settings.news.calendar_lag_days is None else settings.news.lookback_hours, now,
        news_lag_days=settings.news.calendar_lag_days,
    )
    news = database.list_items(
        kind="news",
        important_only=False,
        verified_only=True,
        eligible_only=True,
        published_since=news_window.published_since,
        published_before=news_window.published_before or digest_end(now, settings.timezone),
        limit=500,
        prompt_version=settings.llm.prompt_version,
    )
    papers = database.list_items(
        kind="paper",
        important_only=False,
        verified_only=True,
        eligible_only=True,
        published_since=paper_window.published_since,
        published_before=paper_window.published_before,
        paper_collection_version=PAPER_COLLECTION_VERSION,
        limit=500,
        prompt_version=settings.llm.prompt_version,
    )
    return (
        sorted(news, key=lambda item: float(item["score"]), reverse=True)[
            : settings.news.max_important
        ],
        sorted(papers, key=lambda item: float(item["score"]), reverse=True)[
            : settings.papers.max_important
        ],
    )


def _text_section(title: str, items: List[Dict[str, Any]], empty_text: str = "暂无符合条件的新内容。") -> List[str]:
    lines = [title]
    if not items:
        return lines + [empty_text, ""]
    for index, item in enumerate(items, 1):
        summary = item.get("metadata", {}).get("summary_zh") or item.get("summary", "")
        lines.extend(
            [
                f"{index}. {item['title']}",
                f"   {summary}",
                f"   来源：{item['source_name']} | {item['url']}",
            ]
        )
        if item.get("kind") == "paper":
            lines.append(f"   分类：{PAPER_CATEGORY_LABELS.get(item.get('category'), '其他论文')}")
            transfer_note = item.get("metadata", {}).get("transfer_note", "")
            if transfer_note:
                lines.append(f"   可借鉴：{transfer_note}")
    lines.append("")
    return lines


def _html_section(title: str, items: List[Dict[str, Any]], empty_text: str = "暂无符合条件的新内容。") -> str:
    if not items:
        body = f'<p style="color:#78849a">{html.escape(empty_text)}</p>'
    else:
        cards: List[str] = []
        for item in items:
            metadata = item.get("metadata", {})
            summary = metadata.get("summary_zh") or item.get("summary", "")
            why = metadata.get("why_important", "")
            paper_category = PAPER_CATEGORY_LABELS.get(item.get("category"), "其他论文") if item.get("kind") == "paper" else ""
            transfer_note = metadata.get("transfer_note", "") if item.get("kind") == "paper" else ""
            cards.append(
                '<article style="padding:16px 0;border-bottom:1px solid #e5e9f0">'
                f'<h3 style="margin:0 0 8px;font-size:17px"><a href="{html.escape(item["url"], quote=True)}" '
                'style="color:#155eef;text-decoration:none">'
                f'{html.escape(item["title"])}</a></h3>'
                + (f'<p style="color:#667085">{html.escape(paper_category)}</p>' if paper_category else "")
                + f'<p style="margin:0 0 8px;color:#344054;line-height:1.65">{html.escape(str(summary))}</p>'
                + (
                    f'<p style="margin:0 0 8px;color:#175cd3"><b>为何重要：</b>{html.escape(str(why))}</p>'
                    if why
                    else ""
                )
                + (
                    f'<p style="margin:0 0 8px;color:#175cd3"><b>可借鉴：</b>{html.escape(str(transfer_note))}</p>'
                    if transfer_note else ""
                )
                + f'<small style="color:#667085">{html.escape(item["source_name"])} · '
                f'DeepSeek 重要性 {float(item["score"]):.0f}</small></article>'
            )
        body = "".join(cards)
    return (
        f'<section style="margin:24px 0"><h2 style="font-size:20px;margin:0 0 8px">'
        f'{html.escape(title)}</h2>{body}</section>'
    )


def build_daily_message(
    settings: Settings,
    database: Database,
    site_url: str = "",
    now: Optional[datetime] = None,
    target_date: str = "",
) -> Tuple[EmailMessage, Dict[str, Any]]:
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    reference = digest_reference(target_date, settings.timezone, current)
    local = reference.astimezone(ZoneInfo(settings.timezone))
    usage_date = current.astimezone(ZoneInfo(settings.timezone)).date().isoformat()
    sender = _validated_address(settings.email.username, "email username")
    recipient = _validated_address(
        settings.email.recipient or settings.email.username, "email recipient"
    )
    selection_time = news_snapshot_reference(database, reference, settings.timezone, settings.llm.prompt_version,
                                            news_lag_days=settings.news.calendar_lag_days) if target_date else reference
    news, papers = _selected_items(database, settings, selection_time)
    news_window = build_period_window(
        "news", "auto", settings.timezone,
        24 if settings.news.calendar_lag_days is None else settings.news.lookback_hours, selection_time,
        news_lag_days=settings.news.calendar_lag_days,
    )
    news_title = f"AI 新发布与技术成果（{news_window.label}）"
    paper_batch = paper_batch_info(database, reference, settings)
    paper_title = f"{PAPER_HEADING}（公告日期：{paper_batch['date']}）"
    usage = database.llm_usage_summary(usage_date)
    subject = f"Daily AI Radar｜{local:%Y-%m-%d}｜新闻 {len(news)} · 论文 {len(papers)}"
    if target_date:
        subject += "｜补发"

    text_lines = [
        f"Daily AI Radar · {local:%Y-%m-%d}",
        "来源经过 URL/域名/arXiv 身份校验；论文先高召回初筛，最终语义筛选使用 DeepSeek V4-Pro Thinking max。",
        f"内容日期：{local:%Y-%m-%d}；发送/用量日期：{usage_date}。",
        "",
    ]
    text_lines.extend(_text_section(news_title, news))
    text_lines.extend(_text_section(paper_title, papers, paper_batch["message"]))
    text_lines.append(
        f"{usage_date} DeepSeek 用量：{usage['total_tokens']} / {settings.llm.daily_token_limit} Token，"
        f"估算 ${usage['estimated_cost_usd']:.4f} / ${settings.llm.daily_cost_limit_usd:.2f}。"
    )
    if site_url:
        text_lines.extend(["", f"完整页面：{site_url}"])

    site_link = (
        f'<p><a href="{html.escape(site_url, quote=True)}" style="display:inline-block;padding:10px 16px;'
        'background:#155eef;color:white;text-decoration:none;border-radius:8px">打开完整日报</a></p>'
        if site_url
        else ""
    )
    html_body = (
        '<div style="max-width:720px;margin:auto;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,sans-serif;'
        'color:#101828"><header style="padding:24px;background:#0b1220;color:white;border-radius:12px">'
        f'<small>DAILY AI RADAR</small><h1 style="margin:8px 0">{local:%Y-%m-%d} AI 情报</h1>'
        '<p style="margin:0;color:#cbd5e1">来源硬校验 · V4-Pro 两阶段论文筛选 · 最终 Thinking max</p></header>'
        + _html_section(news_title, news)
        + _html_section(paper_title, papers, paper_batch["message"])
        + '<aside style="padding:14px;background:#f2f4f7;border-radius:8px;color:#475467">'
        f'{usage_date} DeepSeek 用量：<b>{usage["total_tokens"]}</b> / {settings.llm.daily_token_limit} Token；'
        f'估算 <b>${usage["estimated_cost_usd"]:.4f}</b> / ${settings.llm.daily_cost_limit_usd:.2f}。'
        '</aside>'
        + site_link
        + '</div>'
    )

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((settings.email.from_name, sender))
    message["To"] = recipient
    message.set_content("\n".join(text_lines))
    message.add_alternative(html_body, subtype="html")
    return message, {
        "subject": subject,
        "sender": sender,
        "recipient": recipient,
        "news": len(news),
        "papers": len(papers),
        "digest_date": local.date().isoformat(),
        "news_date": news_window.local_date,
        "paper_date": paper_batch["date"],
        "paper_batch": paper_batch,
        "usage_date": usage_date,
        "llm_usage": usage,
    }


def send_daily_email(
    settings: Settings,
    database: Database,
    site_url: str = "",
    now: Optional[datetime] = None,
    smtp_factory: Optional[Callable[..., Any]] = None,
    target_date: str = "",
) -> Dict[str, Any]:
    if not settings.email.auth_code:
        raise EmailConfigurationError("163 SMTP authorization code is missing")
    message, result = build_daily_message(settings, database, site_url, now, target_date)
    factory = smtp_factory or smtplib.SMTP_SSL
    context = ssl.create_default_context()
    with factory(
        settings.email.smtp_host,
        settings.email.smtp_port,
        timeout=30,
        context=context,
    ) as smtp:
        smtp.login(settings.email.username, settings.email.auth_code)
        smtp.send_message(message)
    return result

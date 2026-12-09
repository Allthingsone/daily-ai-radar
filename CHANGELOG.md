# Changelog

## Unreleased

- Add a non-thinking full-abstract scope check for pending paper candidates; retain both v7 research routes and uncertain cases while reusing completed strict decisions and prior full-abstract exclusions.
- Compress rejected strict-screening output to an ID, false selection and bounded reason code; keep selected-item validation, evidence requirements and the existing v7 checkpoint identity.
- Offer an explicitly approved 4M Token / USD 4 manual cumulative ceiling and a date-bounded Dec 9 timeout recovery profile that preserves the original news/paper snapshot and reserves the interrupted legacy call once; daily defaults remain 1M / USD 1.
- Use the saved morning news window when resuming legacy rolling-news digests later the same day.
- Raise the collection job's wall-clock limit to 180 minutes without increasing daily Token or dollar ceilings; add a forced read-only `inspect` phase and saved-state reports to distinguish unfinished screening from mail delivery.
- Commit conservative usage reservations before sending model requests and settle the same row on a response; interrupted runners retain their outstanding reservation across cache restore instead of losing the in-flight call from the budget ledger.
- Move daily collection to the 00:10–05:30 Shanghai window: yesterday's calendar news from 00:10 and D−2 paper announcements from 00:40, with native GitHub fallbacks and out-of-window guards for delayed or legacy dispatcher events.
- Use the same closed calendar dates across collection, mail, pages and default exports; record news date/version so rolling-window success cannot suppress the new collection, while preserving topic rules, daily budgets and actual-date usage accounting.
- Allow an explicitly selected 3M Token / USD 3 cumulative ceiling for a forced manual recovery; keep the manual preset at 2M / USD 2 and scheduled defaults at 1M / USD 1.
- Recheck truncated, still-pending paper candidates with the same high-recall policy and expanded abstracts before Thinking-max screening; reuse existing decisions and cache expanded-input results independently.
- Repair evidence with a small extraction-only request selecting bounded source-span IDs, preserving the original Thinking-max decision; keep unfinished repairs in a separate private draft table and continue charging all calls to the same daily budget.
- Checkpoint valid individual decisions before handling malformed fields or missing rows; retry only affected items in both paper triage and strict screening, preserving exact-evidence validation and bounded retries.
- Restore the latest radar database only after same-day/replay cache lookups miss, so unchanged news in overlapping 48-hour windows reuse validated decisions while daily usage and delivery guards remain date-scoped.
- Log pending strict-screening counts, preserve the v7 prompt/cache identity, and offer a forced opt-in 2M Token / USD 2 recovery ceiling including earlier usage; scheduled defaults remain 1M Token / USD 1.
- Pin the Python 3.9 compatibility test to Ubuntu 22.04 and let Python 3.12 CI complete independently.

- Focus papers on substantive VLA/WAM generalization or robustness, with a separate method-reference route for directly useful robot/control-learning work on failure data, control representations, credit assignment, data collection and targeted evaluation.
- Require a concrete transfer note for method references, without requiring prior VLA/WAM or OOD experiments; expose the note in pages, email and exports and distinguish proposed transfer from demonstrated results.
- Remove independent generic embedding-release and manipulation-benchmark routes; synchronize both prompts, schema gates, relevance scores, display labels and fixtures under prompt version `2026-12-07-v7`, while preserving the news policy.
- Add a research reading map covering action-relevant representations, learning from failure, correction, hindsight relabeling, representation readout and targeted data collection.

- Add QbitAI and AI Era public website articles from their WordPress APIs, preserving the existing news scope, 48-hour window and semantic gates; publisher popularity never becomes article heat.
- Remove the optional Zhihu collector and secret configuration at the user's request; retain QbitAI, AI Era and Juejin without adding a news-data subscription.
- Document the curated domestic publisher list and source access limits.

- Deliver the previous Shanghai announcement day while keeping the news policy, window, 07:00 pre-screen and billing date unchanged.
- Verify historical announcement membership using complete dated official recent lists, resolve cross-lists through primary categories and fetch exact v1 metadata; reject incomplete or unavailable batches.
- Separate digest date, paper date and paper collection version in cache reuse and output selection; label the announcement date and distinguish closures, no new papers, no matches and collection failures.
- Publish from 08:00 Shanghai in both seasons and cap automatic publish attempts at three using shared GitHub history guards in the workflow and Alibaba dispatcher.

- Register the official November 11 and November 26, 2026 Eastern arXiv closures; include the complete Veterans Day and Thanksgiving submission backlogs in the November 13 and November 30 Shanghai digests, with regression coverage for closure days, winter release times, and news reuse.
- Replace the paper scope with VLA/WAM representation research, significant embedding-model releases, and significant robot-manipulation benchmarks; retain the news policy.
- Apply the new scope in both screening stages, validate category-specific gates and relevance dimensions, and add arXiv `cs.IR` and `cs.MM` coverage without keyword prefilters.
- Advance the prompt version to `2026-11-02-v5` so previous-scope decisions cannot enter the current feed; update Pages, dashboard, email, exports, documentation, and isolated demo fixtures.
- Register the official October 12, 2026 Eastern arXiv closure so the October 13 Shanghai news digest can publish without paper-collection failures; carry the October 9–13 submission backlog into October 14's announcement.
- Exercise the shipped closure calendar, no-network holiday collection, news reuse, repeat-publish reuse and the complete post-holiday submission interval in regression tests.
- Checkpoint validated news, paper-triage and final paper decisions per item; isolate unsupported evidence to individual retries without relaxing exact-excerpt validation or publishing partial results.
- Support forced historical digest replays with `target_date`, preserved news snapshots, date-specific Pages archives and email, while accounting for DeepSeek usage on the actual execution date and retaining the live homepage's freshness date.
- Preserve published historical archives across subsequent daily deployments and keep normal daily budget ceilings unchanged.
- Label historical workflow runs with their replay date so the existing timer cannot mistake them for same-day publication success.
- Add an opt-in budget override for a single forced manual rerun (700k Token / USD 1.50 including prior daily usage), without changing scheduled-run defaults.
- Extend both paper-screening stages to driving and indoor vision-language navigation (VLN), including non-large-model methods and task-specific datasets/benchmarks, while preserving the original multimodal autonomous-driving route and unchanged news policy.
- Validate independent VLN/indoor flags and relevance dimensions, add a VLN category, and update Pages, dashboard, email and export scope labels.
- Advance the prompt version to `2026-09-17-v4` and require same-version successful collection state before same-day publication reuse, so old driving-only decisions cannot bypass the expanded screening.
- Route arXiv API HTTP 406 responses to the date-verified official listing fallback without retrying the rejected query; preserve authentication and long-cooldown safeguards.
- Cover API rejection followed by listing rate limits, recovery after `Retry-After`, and failure without partial publication when the fallback remains unavailable.
- Add 30/60-second arXiv rate-limit backoff and honor `Retry-After`, deferring long cooldowns instead of sending early retries.
- Fall back from unavailable, empty or incomplete arXiv search results to complete, date-verified official category listings; verify cross-lists against primary-category new submissions and exclude old papers and replacements.
- Record fallback provenance and API errors, reject incomplete pagination on both collection paths, and leave unavailable submission-time/version metadata unset.
- Handle confirmed arXiv deferred mailing dates as valid days without new papers, so the 2026-09-07 Eastern closure does not block the September 8 Shanghai news digest.
- Carry deferred submission windows into the next actual announcement, including September 4–8 submissions in the September 9 Shanghai batch.
- Record the no-announcement reason in collection details while preserving failures for early or unexpectedly empty scheduled announcements.

## 0.8.2 - 2026-09-04

- Replaced the three custom Alibaba FC CRON groups with one `@every 10m` interval watchdog after production evidence showed no scheduled `workflow_dispatch` events.
- Added an automatic phase resolver that only performs network checks from 07:00 through 10:30 Shanghai time and switches from news pre-screening to arXiv-aware publication at the US Eastern announcement boundary.
- Preserved Pages, active-run, per-phase, and final-delivery duplicate guards so interval wakeups cannot repeatedly spend DeepSeek tokens or send duplicate mail.

## 0.8.1 - 2026-09-03

- Replaced the blocked Cloudflare Worker deployment with an Alibaba Cloud Function Compute 3.0 event function that requires no public HTTP endpoint or `workers.dev` subdomain.
- Added three explicit `CRON_TZ=Asia/Shanghai` timer groups for 07:15–07:55 news screening and 08:05–09:35 arXiv-aware publication retries.
- Preserved Pages freshness, completed-phase, active-run, US daylight-saving, weekend and GitHub-side daily-success duplicate guards.
- Added a non-dispatching `dry_run` mode, outbound request timeouts, a secret-free deployment checklist and Node regression tests for the Alibaba timer event format.
- Kept the five GitHub-native schedules as an independent fallback and moved CI coverage from the retired Cloudflare implementation to the Alibaba FC function.

## 0.8.0 - 2026-09-03

- Added a Cloudflare Worker watchdog that checks at 07:15–07:55 for news pre-screening and every 15 minutes from 08:05–09:35 for final publication.
- Made the watchdog arXiv-aware: it derives the 08:00/09:00 Shanghai release boundary from the current `America/New_York` daylight-saving offset and skips premature weekday dispatches.
- Split GitHub Actions into explicit `news` and `publish` phases so expensive news verification and DeepSeek screening normally finish before the daily arXiv announcement.
- Added same-day successful-run reuse for news and papers. Publication and email retries no longer repeat completed model calls, while failed arXiv readiness checks remain retryable.
- Added Pages freshness, completed-phase, active-run, and existing daily-success guards to prevent duplicate dispatches and emails across Cloudflare and native GitHub fallbacks.
- Removed the ineffective 03:10–04:30 delay-compensation schedules and retained the five 08:10–09:30 GitHub-native schedules as independent fallbacks.
- Added a secret-safe Cloudflare deployment guide plus Python and Node regression coverage for the split workflow, UTC schedule, duplicate guards, and US daylight-saving boundary.

## 0.7.0 - 2026-08-31

- Replaced the 150-result, keyword-targeted arXiv query with the official latest-announcement submission interval across nine relevant CS/EESS/stat categories.
- Added complete `start`/`max_results` pagination driven by `opensearch:totalResults`, with arXiv's recommended three-second delay between pages and no project-side total cap.
- Preserved first-publication time, last-update time, arXiv version number, and initial-versus-updated record metadata; only papers first published in the current Asia/Shanghai day enter the daily pipeline.
- Added a V4-Pro non-thinking, high-recall triage pass over every verified daily paper using compact abstract excerpts.
- Kept full-abstract final paper selection on V4-Pro Thinking `max` with the existing MLLM/VLA × autonomous-driving × substantive-application hard gate.
- Raised the default daily Token cap to 500k while keeping the USD 1 cost cap; exhaustion still fails closed before database publication, Pages deployment, or email instead of emitting a partially screened digest.
- Added per-run stage counts and per-stage LLM usage for news, paper triage, and paper final screening so a zero-result day can be audited.
- Added five 03:10–04:30 Asia/Shanghai delay-compensation triggers while retaining five authoritative 08:10–09:30 fallbacks; too-early attempts stop before LLM calls and the first complete success suppresses the remaining runs.
- Added offline coverage for all-page arXiv collection, date-only queries, version metadata, two-stage model parameters, usage breakdown, and pipeline stage counts.

## 0.6.0 - 2026-08-30

- Added five Asia/Shanghai schedule attempts at 07:30, 07:50, 08:10, 08:30, and 08:50, guarded by a date-scoped successful-delivery marker.
- Prevented backup triggers from cancelling active runs, and made SMTP failure eligible for the next scheduled retry.
- Added a manual `force` input for intentional same-day reruns without weakening automatic deduplication.
- Restricted model news to major foundation LLM or multimodal model releases and material upgrades.
- Restricted dataset and benchmark news to autonomous-driving applications.
- Required research-result news to be both important and backed by a collector-verified community heat signal.
- Added a separate `community-trending` route for substantive, highly discussed AI topics.
- Added the official Hacker News API adapter with points, comment counts, rank, and discussion URLs.
- Added a Juejin AI hot-list adapter with rank, heat, views, likes, comments, favorites, and Schema.org publication-time verification.
- Kept the CSDN hot-list adapter available but disabled it by default because CI-style article requests currently cannot reliably verify publication dates.
- Restricted community-originated items to the `community-trending` route so a discussion post cannot become proof of an official release or research result.
- Prevented DeepSeek from inventing heat: collector metadata is the final gate even when the model claims a topic is trending.
- Preserved community metrics through event deduplication and displayed them on Pages as discussion signals rather than proof of fact.

## 0.5.1 - 2026-08-30

- Raised the V4-Pro output allowance from 8,192 to 32,768 tokens and the request timeout from 180 to 600 seconds for max-effort reasoning plus structured JSON.
- Reduced default candidate batches and added recursive splitting when DeepSeek returns `finish_reason=length`, avoiding an identical paid retry.
- Added validation feedback to non-truncation retries instead of sending the same prompt again.
- Printed tracked tokens and estimated cost even when screening fails.
- Added a same-day GitHub Actions state cache that is saved on failure, so billed failed-call usage is restored before another run and remains subject to the project caps.

## 0.5.0 - 2026-08-29

- Replaced deterministic production selection with mandatory `deepseek-v4-pro` semantic screening in Thinking `max` mode.
- Kept URL/domain, publication-time, source provenance, and arXiv identity checks outside the model.
- Excluded entries whose source does not provide a parseable publication timestamp, and guarded against implausible future timestamps.
- Added separately editable system, news, and paper prompts with prompt version and SHA-256 audit metadata.
- Added strict JSON decision validation and fail-closed behavior; there is no automatic Flash or keyword-score fallback.
- Added per-call prompt/completion/reasoning/cache token accounting and estimated peak/off-peak DeepSeek cost.
- Added 250k-token and USD 1 daily caps, including same-day usage carry-forward between fresh GitHub runners.
- Added DeepSeek usage to the Pages snapshot, JSON output, CLI status, and workflow logs.
- Added optional 163 SMTP daily email using one account as sender and recipient with credentials stored only in Actions Secrets.

## 0.4.0 - 2026-08-29

- Added a self-contained static site builder for GitHub Pages.
- Added client-side news/paper, important/all, paper today/recent, and text-search controls.
- Published per-item provenance, collection runs, and source-health evidence in the static snapshot.
- Added a daily GitHub Actions workflow that tests, collects, builds, and deploys at 08:37 Asia/Shanghai.
- Added JSON, Markdown, and RSS links to the Pages site and a configurable RSS channel URL.
- Added `DAILY_RADAR_USER_AGENT` so deployments can identify their arXiv contact without committing an email address.
- Added regression coverage ensuring old papers remain available in the recent view but never enter today's digest.

## 0.3.0 - 2026-08-03

- Changed news scope from broad AI coverage to concrete release/result events across all AI fields.
- Added a hard two-part news gate: release action plus technical artifact, or result action plus research evidence.
- Kept multimodal and autonomous-driving terms as ranking preferences rather than news requirements.
- Added title-anchored checks for editorial/community sources to avoid old events mentioned deep in an article.
- Excluded sponsored, paid and advertorial content from the news feed.
- Added model, research-result, dataset/benchmark, open-source tool, product/API and hardware/robotics event types.
- Versioned news eligibility so records accepted by older broad rules no longer appear in the default feed.

## 0.2.1 - 2026-08-03

- Made the default paper view use the Asia/Shanghai calendar day.
- Kept the 96-hour paper window as an explicit backfill view instead of presenting it as today.
- Added Today / Recent / History period controls and full publication timestamps.
- Made daily exports include only today's papers by default, with explicit CLI overrides.
- Added regression tests for local-day boundaries and stale-paper exclusion.

## 0.2.0 - 2026-08-03

- Physically separated demo data from the real database.
- Removed all preview-only records from the active database.
- Added per-source allowed-domain policies and feed redirect validation.
- Added item URL reachability checks and final-domain verification.
- Added arXiv ID-to-official-URL identity checks.
- Added source health history, source API and dashboard provenance panels.
- Added `verify` and `purge-demo` CLI commands.
- Restricted the default dashboard and exports to verified records.
- Added bounded network retries and sequential recovery for failed feeds.

## 0.1.0 - 2026-08-03

- Initial RSS/Atom and arXiv collectors.
- Transparent news and paper scoring.
- SQLite, CLI, dashboard, feedback and multi-format exports.

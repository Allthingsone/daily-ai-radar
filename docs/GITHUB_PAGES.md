# GitHub Pages + DeepSeek + 邮件部署说明

这一版不需要常驻服务器。阿里云函数计算 FC 负责准时唤醒，GitHub Actions 每天在云端启动临时运行器完成采集、验证、筛选和静态页面生成；GitHub Pages 保存并提供最后一次成功生成的页面。电脑和手机都可以关机。

## 需要准备的账号与设置

需要 GitHub、DeepSeek API 和已开通函数计算的阿里云账号；邮件推送还需要已开启 SMTP 的 163 邮箱。新闻 RSS、Hacker News、掘金、量子位和新智元官网与 arXiv 采集本身不需要 API Key。国内媒体读取公众号同名官网的公开文章，无需新增社区账号或新闻数据服务 Secret。知乎不接入，CSDN 默认停用。

推荐创建公开仓库，例如 `daily-ai-radar`。GitHub Free 可以为公开仓库使用 Pages；私有仓库发布 Pages 取决于 GitHub 付费方案。

仓库需要完成以下设置：

1. 打开 `Settings → Pages`，在 `Build and deployment → Source` 选择 `GitHub Actions`。
2. 打开 `Settings → Secrets and variables → Actions → Variables`，新增仓库变量：
   - 名称：`ARXIV_CONTACT_EMAIL`
   - 值：你可以接收联系邮件的地址，例如 `name@example.com`
3. 在同一页切换到 `Secrets`，新增：
   - `DEEPSEEK_API_KEY`：DeepSeek 开放平台生成的 API Key。
   - `DAILY_RADAR_EMAIL_USERNAME`：163 邮箱地址。
   - `DAILY_RADAR_EMAIL_AUTH_CODE`：163 邮箱客户端授权码，不是网页登录密码。

收件地址默认就是 `DAILY_RADAR_EMAIL_USERNAME`，无需再提供第二个邮箱。当前工作流把邮件发送视为每日交付的一部分；若两个邮件 Secret 缺失或 SMTP 发送失败，本次任务不会写入成功标记，后续备用触发会继续重试，并保留上一版成功页面。

`ARXIV_CONTACT_EMAIL` 用于让 arXiv 识别客户端，不是登录凭据。它会出现在发往数据源的 User-Agent 中；如果不希望使用主邮箱，可填写专门的联系邮箱或别名。

不要把 DeepSeek Key、GitHub 密码、Personal Access Token、邮箱密码或 SMTP 授权码写入文件、Issue 或聊天。GitHub Pages 发布使用 Actions 自动提供的短期 `GITHUB_TOKEN`；阿里云外部触发需要的仓库级 fine-grained token 只保存在 FC 环境变量或 KMS 中，设置方法见 [`ALIYUN_FC_DISPATCHER.md`](ALIYUN_FC_DISPATCHER.md)。

## 首次上传

如果从新目录首次上传，可以在本机执行：

```bash
cd /Users/fangzekuan/Desktop/Daily_Paper
git init
git add .
git commit -m "Add Daily AI Radar GitHub Pages preview"
git branch -M main
git remote add origin https://github.com/YOUR_NAME/daily-ai-radar.git
git push -u origin main
```

也可以先运行 `gh auth login`，再使用 GitHub CLI 创建并推送仓库。不要把登录时出现的设备验证码发送给其他人。

推送后进入仓库的 `Actions` 页面，选择 **Daily radar and GitHub Pages**，点击 **Run workflow** 做第一次手动运行。成功后，部署地址通常是：

```text
https://YOUR_NAME.github.io/daily-ai-radar/
```

准确地址会显示在本次工作流的 `deploy` 环境中。

## 每日更新机制

工作流文件是 [`.github/workflows/pages.yml`](../.github/workflows/pages.yml)：

```text
阿里云 FC 每 10 分钟检查一次；00:10 起自动预处理昨天全天的新闻
        ↓
抓取并验证新闻 → DeepSeek 新闻筛选 → 保存当天状态，不发邮件
        ↓
阿里云 FC 北京时间 00:40 起进入发布阶段（不等待当天 arXiv 公告）
        ↓
按官方日期名单完整抓取北京时间前天公告，并按 ID 获取 v1 摘要
        ↓
校验 arXiv ID → 非思考高召回初筛 → 非思考完整摘要范围核验 → Thinking max 复筛
        ↓
复用 07 点已筛选新闻；若预处理未成功则自动补采新闻
        ↓
检查当天 Token / 估算费用双限额
        ↓
生成 HTML + JSON + Markdown + RSS
        ↓
发布到 GitHub Pages，并通过 163 SMTP 发送邮件
        ↓
仅在邮件和 Pages 均成功后保存当日成功标记
```

阿里云 FC 每 10 分钟的唤醒是状态检查，不是重复采集：北京时间 00:10–05:30 之外会立即结束且不访问网络；窗口内先检查当天 Pages、同阶段成功记录和运行中的工作流。GitHub 原生定时在 00:10 兜底新闻预筛，在 00:50、01:10、01:30、01:50、02:10 兜底发布。非强制触发若延迟到窗口外会直接跳过，包括尚未更新的旧阿里云早上触发；需要在其他时间手动补跑时勾选 `force`。成功标记按北京时间日期保存，首次完整成功后后续运行在调用 DeepSeek 前退出。`cancel-in-progress=false`，备用事件不会取消正在执行的任务。

日报日期 D 对应新闻 D−1、论文 D−2，日期均按北京时间计算。例如 12 月 10 日凌晨发送 12 月 9 日新闻和 12 月 8 日公告论文。停刊日根据目标公告日期判定，新闻照常发送；接口错误和不完整数据仍记为失败，不能混同为没有论文。

新闻从 00:10 开始预处理，只保留 D−1 的 00:00（含）至 D 的 00:00（不含）。发布阶段复用同一窗口的新闻状态并处理 D−2 论文。若新闻预处理失败会补采；重试必须匹配日报日期、新闻日期、论文日期与采集版本，旧 48 小时窗口的成功记录不会被当成新窗口已完成。邮件、网页和默认 JSON/Markdown/RSS 导出均使用相同窗口。

手动运行默认遵守当日去重、预算停止标记和三次自动发布尝试上限。失败次数由 GitHub 工作流历史核验，原生定时与 FC 触发共用；达到上限后任务仅记录跳过，不再调用模型或发送邮件。`force` 可在排查后手动重试，日常预算保持不变，并复用当日已完成的新闻与论文筛选，只继续未完成部分。

采集作业最长 180 分钟，避免 Thinking max 逐批处理被原先的 60 分钟时限中断；费用和 Token 上限不变。每次模型请求发出前先持久化保守费用预留，收到用量后原位结算；被强制终止而没有返回的请求仍计入缓存账本。恢复后与结束前的日志会输出累计用量、检查点数和最近调用。只想诊断时可选 `phase=inspect`、`force=true`，不启用临时预算；该阶段只读缓存，不采集、不调用模型、不发信、不发布，也不会另存状态缓存。

筛选结果按候选原文、模型实际输入、规则版本及 Prompt 哈希保存逐项检查点。证据不匹配/过长、布尔字段或分数错误、响应漏项时，先保存同批合法结果，只重试出错或缺失项；重复/未知 ID 和无法解析的 JSON 仍视作整批无效，避免误配论文。所有条目仍需通过完整字段和原文证据检查，不发布部分结果。

证据问题使用单独的引文修复：已有 Thinking max 判断先保存到非公开草稿表，同一 V4-Pro 以非思考模式从程序提供的短原文片段中选择编号，不能修改筛选结论、分数或摘要。修复调用最多输出 1,024 Token，且同样计入总预算。未知/重复编号、空证据、额外字段或请求失败均不能发布；后续恢复只修复草稿的引文。字段错误及漏项仍按原流程逐项重试。

为减少 480 字符摘要开头导致的保守入围，未完成且摘要被截断的候选会按相同高召回规则补读最多 8,000 字符，再交给 Thinking max 精筛。补读每批最多 20 篇，失败重试和拆批均保留完整输入，断点按实际输入区分；已完成的精筛结果继续复用。筛选方向、v7 Prompt、新闻规则和默认预算不变。

状态缓存按“当前执行日 → 补跑目标日 → 最近一次数据库”依次恢复；输入完全相同的逐项判断可复用，正文、热度信号或规则变化会使检查点失效。日历窗口、日期与成功标记独立核验，费用按实际调用日累计。保持 v7 Prompt 哈希，已有逐项检查点不会仅因调整调度而失效。

跨天补跑请同时设置 `phase=publish`、`force=true`、`target_date=YYYY-MM-DD`，日期必须是北京时间的过去某一天，例如 `2026-09-25`。留空 `target_date` 则保持原有当日运行方式。跨天补跑有以下约束：

- 必须恢复目标日已完成、且 Prompt 与日期策略一致的新闻状态；日历模式仍取目标日报日期的昨天，不用今天的 RSS 替代历史新闻。旧版本归档须使用原日期配置。缺失对应新闻快照会在付费论文调用之前失败。
- `target_date` 表示日报日期 D，当前论文取 D−2 的北京时间公告。官方近期列表保留最近若干公告日；更早的批次需要已保存的成功采集状态。无法核实历史名单时明确停止，不把最新批次混入历史日报。
- 补跑发布到 `archive/YYYY-MM-DD/`，首页增加历史入口，原首页快照及其更新时间保持不变，避免今日定时任务误以为已发布。后续正常发布会保留这些历史归档；归档读取失败时停止部署，避免误删。
- 邮件标注目标日期和“补发”，成功标记归属于目标日；新调用费用仍计入实际执行日，会占用执行日的正常预算。缓存优先恢复执行日账本，其次恢复目标日状态，不清零失败调用的费用。

若已确认允许本次补跑使用更高费用额度，可同时勾选 `rerun_budget`，并通过 `rerun_budget_ceiling` 选择已获批准的累计上限：默认 `2` 为 2,000,000 Token / $2，`3` 为 3,000,000 Token / $3，`4` 为 4,000,000 Token / $4。仅在手动且 `force=true` 的该次运行中生效，此前用量仍计入。配置文件中的日常 1,000,000 Token / $1 上限不变；后续定时任务不会自动获得更高费用额度。普通补跑不要勾选该项，也不要选择未获批准的上限。

`recovery_profile` 平时保持 `none`。`dec9-timeout` 仅用于 2026-12-09 已获批的 $4 补跑：运行时保留原 12 月 8 日论文与当天早上已保存的新闻，核对中断前账本与检查点，为未返回用量的第 034 批请求补记一次保守费用预留，然后继续筛选。它不修改日常配置，不会重新抓取新闻，日期或旧状态不符时停止；跨过北京时间午夜不再发送模型请求。日常任务仍是前天论文和昨天新闻。

页面上的开关是只读的前端筛选：

- `AI 重大发布与热议 / VLA/WAM · Embedding · 机械臂`（论文覆盖 VLA/WAM 表征、重要 embedding 模型发布与重要机械臂 benchmark）
- `精选 / 全部`
- 论文 `今日 / 近 4 日`
- 标题、摘要、作者和标签搜索

其中“今日”按 `Asia/Shanghai` 自然日计算。旧论文可以出现在“近 4 日”，但不会填入“今日”。

社区热议当前来自 Hacker News 官方 API 和掘金人工智能热榜；榜单排名与互动量会显示在条目卡片中。国内媒体还包括量子位、新智元官网的公开文章，使用相同的新闻筛选门槛。CSDN 适配器因原文日期在 CI 环境中无法稳定核验而默认停用。详细来源矩阵和公众号接入边界见 [`COMMUNITY_SOURCES.md`](COMMUNITY_SOURCES.md)。

如果全部来源不可用、DeepSeek Key/邮件 Secret 缺失、SMTP 失败、模型响应不合法或预算耗尽，构建会失败，Pages 不会被空页面覆盖，也不会写入当日成功标记。普通失败可在三次尝试范围内由下一个备用时间重试；预算耗尽会立即保存按实际计费日期隔离的停止标记，后续自动触发直接跳过，不再采集或调用模型，次日自动使用新日期。跳过的任务可能显示绿色，但摘要会注明日报尚未完成，不能视作发信成功。该保护在 GitHub 工作流执行，现有阿里云调度无需更新。部分新闻来源失败时，系统会继续处理其他可验证结果，并把失败记录展示在“来源健康”区域。

每次 DeepSeek 调用都会保存输入、输出、推理、缓存 Token 和按官方峰谷价估算的费用，并区分新闻、论文初筛和论文复筛。默认上限为每天 1,000,000 Token 与 1 美元，任一不足以支持下一次请求即停止；全量论文尚未筛完时不会继续发布或发信。由于 GitHub Runner 每次都是新机器，工作流会同时从现有 Pages 的 `data/latest.json` 与 Actions 当日状态缓存恢复累计量。状态缓存在采集失败后也会执行保存，因此手动重试不会把已计费的失败调用重新当成零用量。响应中断会有限重试；缺失服务端用量的调用按估算输入与最大输出预留费用，并在账本错误字段注明，不当成免费调用。

已通过校验的决定也会逐条存入同一状态缓存，覆盖新闻、论文初筛和论文复筛。仅复用候选输入、模型、推理配置、Prompt 版本和内容均一致的决定；严格原文摘录校验失败时，会记录对应论文和不支持的引文并单独重试。无效决定不写入断点，未完成整轮筛选也不发布部分日报。

V4-Pro 的 Thinking `max` 会让推理 Token 与最终 JSON 共用输出额度。项目给单次调用最多 32,768 Token；如果仍以 `finish_reason=length` 截断，程序立即把候选批次拆成两半分别处理，而不是原样重试同一请求。每日 Token 与费用双限额仍优先约束实际可用的 `max_tokens`。

## 本地预览

不采集、只用当前数据库生成页面：

```bash
daily-radar build-site --output site
python3 -m http.server 8765 --directory site
```

然后访问 <http://127.0.0.1:8765>。本地 `site/` 被 Git 忽略，因为正式部署会在 Actions 中重新生成。

## 第一版的边界

- Pages 是静态只读站点，不支持收藏、已读或“不相关”反馈写入。
- 每次 Actions 使用临时运行器；这一版发布当前日报和近 4 日论文，不保存完整在线历史数据库。
- GitHub 自带的备用定时仍可能因高负载延迟；准点启动依赖已更新、能够访问 GitHub 且 Token 未过期的阿里云 FC 函数，不构成绝对交付时间保证。若事件延迟到凌晨窗口外，会记录跳过，等待人工决定是否补跑。
- GitHub 可能在公开仓库长期无活动后停用原生定时；阿里云 FC 的 `workflow_dispatch` 应定期检查，Token 过期前需要轮换。
- 费用是根据官方公开单价和返回 Token 估算；最终扣费以 DeepSeek 控制台账单为准。
- Actions 状态缓存只保存 SQLite 数据库中的公开候选、筛选结果和用量记录，不包含 DeepSeek Key、邮箱授权码或 Prompt 正文；DeepSeek 控制台账单仍是最终费用依据。

GitHub 的相关官方说明：

- [使用自定义工作流发布 GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages)
- [配置 GitHub Pages 发布源](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)
- [GitHub Actions 定时事件](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
- [阿里云函数计算定时触发器](https://help.aliyun.com/zh/functioncompute/time-triggers)

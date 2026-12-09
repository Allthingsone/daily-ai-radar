# Daily AI Radar

一个可解释、可本地运行的每日情报项目：

1. 聚合重大 AI 基座模型、重要工具/硬件、自动驾驶数据集与 Benchmark、重要且热议的科研成果，以及有可验证互动量的社区热议，并将同一事件的多个来源折叠到一起。
2. 收集 VLA／WAM（世界动作模型）的泛化与鲁棒性论文，以及直接支持课题的机器人学习方法参考，优先关注表征学习、少量数据和失败经验利用。

当前版本是 **v0.8.2 阿里云间隔看门狗版**。程序负责来源真实性、时间窗口、社区互动量、去重和 arXiv 身份校验。新闻与论文严格复筛使用 `deepseek-v4-pro` 的 Thinking `max`；目标公告批次的全量初筛使用同一个 V4-Pro 的非思考模式降低 Token 消耗。关键词分数不再决定正式 Feed，模型也不能凭空声明某条内容“很热”。

## v0.8.2 已包含

- 16 个启用来源，包括官方博客、媒体、GitHub Releases、Hacker News 官方 API 与掘金人工智能热榜；Anthropic 和 CSDN 候选源因当前无法稳定核验发布时间而保留为禁用状态。
- arXiv `cs.CV/cs.RO/cs.AI/cs.LG/cs.CL/cs.IR/cs.MM/cs.SY/eess.SY/eess.IV/stat.ML` 当天公告批次全量采集：按官方美东公告计划解析对应提交区间，自动分页到 `totalResults` 末尾，不再截断为 150 条。
- URL 规范化、精确去重和相似标题事件聚类。
- 新闻方向不限，但模型发布只收重大基座模型；数据集/Benchmark 只收自动驾驶；科研成果必须同时重要且具有采集器验证的社区热度。
- 独立的“社区热议”类别，当前使用 Hacker News 积分/评论与掘金 AI 热榜的热度/浏览/点赞/评论/收藏；页面明确提示这些指标是讨论信号，不是一手事实证明。
- 社区热度由结构化互动量和配置门槛确定，DeepSeek 只能解释这些信号，不能从标题语气或自身记忆猜测热度。
- arXiv 查询不预先要求 VLA/WAM 或泛化/鲁棒性关键词；全量已验证论文先做高召回语义初筛，候选再用非思考模式核验完整摘要中的研究对象和具体方法，保留项进入 Thinking `max` 严格复筛。
- 论文采用“VLA/WAM 泛化与鲁棒性 + 方法参考”两个入口；方法参考需有具体可借鉴机制或评测工具，不要求已经用于 VLA/WAM。通用 embedding 发布和普通机械臂 benchmark 不作为独立入口，新闻筛选范围不变。
- 分别保存 arXiv 首次提交时间、公告时间和版本号；每天凌晨处理北京时间前天的公告批次，按官方名单核验 ID 后读取初版摘要。
- 固定使用 `deepseek-v4-pro`；新闻与论文严格复筛开启 Thinking `max`，论文高召回初筛关闭 Thinking，不自动降级到 Flash 或硬编码评分。
- 新闻、论文初筛、论文复筛和系统 Prompt 独立存放在 `prompts/`，每条判断记录 Prompt 版本与 SHA-256。
- 每次 API 调用记录输入、输出、推理、缓存 Token 与估算费用，并按新闻、论文初筛、论文复筛展示阶段用量；每日 100 万 Token / 1 美元双限额。
- GitHub Pages 显示当日 DeepSeek 用量；同一天重复运行会从 Pages 与 Actions 当日状态缓存恢复累计量，失败调用也不会在下一次运行中丢失。
- V4-Pro 最大思考使用 32,768 输出 Token 上限；若仍返回 `finish_reason=length`，程序会自动拆小候选批次，不会原样重复同一个截断请求。
- 163 SMTP 定时邮件；同一个邮箱可同时作为发件和收件账号。
- SQLite 历史库、收藏/已读/不相关反馈。
- FastAPI Dashboard，以及 JSON、Markdown、RSS 导出。
- 可直接发布的 GitHub Pages 静态站点，支持内容类型、精选范围、论文日期和全文搜索切换。
- 阿里云函数计算 FC 每 10 分钟唤醒一次轻量看门狗；代码只在北京时间 00:10–05:30 执行状态检查，00:10 起预筛昨天的新闻，00:40 起筛选前天公告的论文并生成 Pages 和邮件。
- 发布阶段复用当天相同 Prompt 版本的已完成新闻状态；若邮件或 Pages 失败，后续重试也复用相同版本的新闻/论文结果，避免重复消耗 Token。修改筛选版本后不复用旧规则的成功记录。
- GitHub Actions 在 00:10 兜底预筛新闻，00:50、01:10、01:30、01:50、02:10 兜底发布；首次完整成功后其余触发直接退出。非强制运行若延迟到凌晨窗口外也直接跳过，手动 `force` 补跑可继续执行。
- 逐条 URL 可达性检查、发布域名白名单和 arXiv ID 一致性校验。
- 逐来源健康记录：Feed 原始 URL、最终 URL、HTTP 状态、条目数、耗时和错误。
- 真实数据库与演示数据库物理隔离；正式导出只包含已验证结果。
- 采集运行记录额外保存“当日查询、来源验证、初筛候选、初筛淘汰、严格复筛、最终入选”数量，出现 0 条时可以定位具体阶段。
- 论文页默认显示北京时间前天公告的本期论文；新闻使用昨天 00:00（含）至今天 00:00（不含）的日历窗口。邮件、网页和默认导出统一标注新闻日期与论文公告日期，另提供显式历史视图。
- 离线演示数据和单元测试。

## 5 分钟启动

当前项目兼容 Python 3.9+。

```bash
cd /Users/fangzekuan/Desktop/Daily_Paper
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e .

export DEEPSEEK_API_KEY="你的 DeepSeek API Key"
daily-radar init
daily-radar collect --kind all
daily-radar serve
```

打开 <http://127.0.0.1:8000>。默认主库不包含任何演示条目。

运行真实采集：

```bash
daily-radar collect --kind all
daily-radar export
daily-radar build-site --output site
```

重新审计已经保存的链接和来源域名：

```bash
daily-radar verify --kind all
```

演示数据默认写入独立的 `data/demo_radar.db`，不会进入真实 Dashboard、统计或导出：

```bash
daily-radar seed-demo
DAILY_RADAR_DB=data/demo_radar.db daily-radar serve --port 8001
```

如果只想运行其中一个管线：

```bash
daily-radar collect --kind news
daily-radar collect --kind paper
```

查看数据库状态：

```bash
daily-radar status
```

## 工作流

```mermaid
flowchart LR
    A[RSS / Atom / 社区榜单 API / arXiv] --> B[规范化]
    B --> C[URL 去重与新闻事件聚类]
    C --> V[链接可达性 + 来源域名验证]
    V --> D[新闻 V4-Pro / Thinking max]
    V --> T[前天公告论文 V4-Pro / 非思考高召回初筛]
    T --> S[完整摘要范围核验 / 非思考模式]
    S --> F[保留候选 / Thinking max 复筛]
    D --> E[严格新闻路线 + 社区热议判断]
    E --> H[精选结果]
    F --> H
    H --> I[(SQLite)]
    I --> J[Dashboard]
    I --> K[JSON / Markdown / RSS]
```

DeepSeek 是正式 Feed 的唯一语义裁判。论文初筛只在能明确排除全部目标方向时拒绝，不确定项必须进入严格复筛。Key 缺失、模型配置被降级、响应字段不完整、预算耗尽或 API 调用失败时，任务会停止，不会发布只完成一部分筛选的日报，也不会静默回退到关键词评分；上一版已成功部署的 Pages 会继续保留。

通过校验的每条新闻、论文初筛和复筛决定会立即保存为独立断点。证据摘录不符合原文或超长时，保留已有判断，只让同一 V4-Pro 的非思考模式选择程序提供的短引文编号，不重新生成摘要、分数和筛选结论。只有引文通过逐字校验后才成为有效断点；修复失败的草稿单独保存，不能进入 Feed，后续仅继续修复。全部筛选完成才发布。

跨天补跑可在 Actions 手动运行中设置 `phase=publish`、`force=true`、`target_date=2026-09-25`（替换为实际日期）。补跑复用目标日新闻，并生成独立的 `archive/YYYY-MM-DD/` 页面及补发邮件，不把历史日报冒充今日更新。计费用量按实际调用日累计，默认预算不变；条件和操作见 [GitHub Pages 部署说明](docs/GITHUB_PAGES.md)。

## 配置

- [`config/settings.yaml`](config/settings.yaml)：时间窗口、arXiv 分类、DeepSeek、预算、Prompt 路径和 SMTP 主机设置。
- [`config/sources.yaml`](config/sources.yaml)：新闻来源、采集适配器、来源等级和社区热度门槛。
- [`docs/COMMUNITY_SOURCES.md`](docs/COMMUNITY_SOURCES.md)：国内媒体与社区来源、真实性边界及接入限制。
- [`prompts/news_screening.md`](prompts/news_screening.md)：新闻筛选 Prompt。
- [`prompts/paper_triage.md`](prompts/paper_triage.md)：目标公告批次全量论文高召回初筛 Prompt。
- [`prompts/paper_scope.md`](prompts/paper_scope.md)：完整摘要的研究范围核验，排除明确无关候选。
- [`prompts/paper_screening.md`](prompts/paper_screening.md)：论文筛选 Prompt。
- [`prompts/system.md`](prompts/system.md)：共同的安全与事实边界 Prompt。
- [`prompts/README.md`](prompts/README.md)：后续修改、验证和升级 Prompt 的步骤。
- [`.env.example`](.env.example)：秘密和运行时环境变量示例。

来源等级：

- `tier: 1`：官方博客、研究机构、项目 Release 等一手源。
- `tier: 2`：有编辑流程的媒体或技术博客。
- `tier: 3`：社区和发现渠道；可以提供热度信号，但不能压过一手来源。

任何单个 Feed 失败都不会中断整个任务，失败会写入 `source_checks` 和 `runs` 表，并显示在 Dashboard 的“来源健康与采集凭据”区域。

每个来源在 `sources.yaml` 中都有显式 `allowed_domains`。普通官方/媒体来源的文章域名不匹配时，不进入默认页面；社区发现源可以链接到外部网站，但会明确显示为“外链可访问”，不会伪装成一手来源。

### DeepSeek 与 Prompt

复制 `.env.example` 中需要的值到当前 shell 或 `.env` 管理工具：

```bash
export DEEPSEEK_API_KEY="your-key"
```

项目调用 DeepSeek OpenAI-compatible `/chat/completions`，请求固定包含 `model=deepseek-v4-pro`、`thinking.enabled`、`reasoning_effort=max` 和 JSON Output。项目不会自动读取 `.env`，可使用 shell、direnv 或 GitHub Actions Secrets 注入。

模型名、Thinking 参数和峰谷价格均以 DeepSeek 官方文档为依据：[Models & Pricing](https://api-docs.deepseek.com/quick_start/pricing/)、[Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/)、[Chat Completions API](https://api-docs.deepseek.com/api/create-chat-completion/)。

修改筛选标准时直接编辑 `prompts/news_screening.md`、`prompts/paper_triage.md` 或 `prompts/paper_screening.md`，保留 `{{schema_json}}` 与 `{{candidates_json}}` 两个占位符，然后同步递增 `config/settings.yaml` 中的 `prompt_version`。代码仍会严格校验候选 ID、布尔门槛、分类和各维度分数，避免 Prompt 改动破坏数据结构。

修改后可先做完全离线的检查，不会消耗 Token：

```bash
daily-radar validate-prompts
python -m unittest discover -s tests -v
```

## 筛选逻辑

### 新闻

程序先验证来源、发布时间及可用的社区互动量，再让 DeepSeek 根据完整候选判断：

```text
新闻主 Feed = 重大基座模型发布
              OR 重要 AI 产品/工具/硬件发布
              OR 自动驾驶数据集/Benchmark 发布
              OR 同时重要且有可验证热度的科研成果
              OR 有可验证热度且具实质价值的社区讨论
```

小型任务模型和例行模型更新、非自动驾驶数据集/Benchmark、没有合格热度信号的科研成果，以及观点评论、教程、旧闻、传闻、融资并购、司法监管和 Sponsored/付费软文不进入新闻 Feed。最终语义判断来自 DeepSeek；`has_verifiable_heat_signal` 会由程序再次与采集器指标核对，模型无法伪造。社区原帖只能作为 `community-trending` 入选，不能直接充当模型、产品或科研成果正式发布的一手证明。

新闻来源覆盖国内外：保留海外官方公告、媒体与 Hacker News、掘金，新增头部 AI 公众号同名媒体**量子位、新智元**的官网公开文章。所有国内候选沿用上面的方向和入选门槛，不因公众号知名而自动入选，不用账号粉丝量代替文章热度。媒体读原始发布时间，并统一限定到北京时间昨天全天。国内来源无需额外的新闻数据服务订阅或密钥；知乎按用户选择不接入。来源规模依据和访问限制见 [`docs/COMMUNITY_SOURCES.md`](docs/COMMUNITY_SOURCES.md)。

同一事件合并时，页面优先展示等级更高的一手来源，并只在“同一事件”区域保留通过验证的其他报道链接。

### 论文

每天的日报日期记为 D，新闻日期为 D−1（`news.calendar_lag_days: 1`），论文公告日期为 D−2（`papers.announcement_lag_days: 2`）。例如 12 月 10 日凌晨处理 12 月 9 日新闻和北京时间 12 月 8 日公告的论文。凌晨重试与历史补跑都保持同一日历窗口，不把“最近 24 小时”当作“昨天”。程序根据 [arXiv 官方公告计划](https://info.arxiv.org/help/availability.html)区分停刊日，并在官方 `/recent` 列表中逐页定位目标日期；不会用作者提交时间推测实际公告归属。新闻筛选方向与 arXiv 分类范围不变，不添加关键词预筛。

官方近期列表必须完整覆盖目标日期。每个分类的日期、页数、条目数量和 ID 都需一致；交叉收录还需在主分类的同日新增名单中确认，排除旧论文新交叉收录和修订。随后按确定的 ID 分批请求 API 的 `id_list`，指定 `v1` 获取初版完整摘要；每批最多 50 篇，论文元数据请求至少保留 60 秒超时，避免大批量历史查询超时。保留原始提交时间，不将它当成公告时间。[API 文档](https://info.arxiv.org/help/api/user-manual.html)。

所有 arXiv 请求串行且间隔至少 3 秒，429 继续遵守退避和 `Retry-After`。日期未出现且不能由完整历史列表确认、分页缺失、摘要缺失、网络故障和限流均保留为采集错误。正常停刊日不访问 arXiv、不调用论文模型；已确认没有新增或没有符合关注方向的论文也正常完成，邮件和网页说明原因，新闻照常发布。每个日报日期的自动发布最多尝试 3 次，GitHub 原生调度和阿里云调度共用失败记录；达到上限后停止自动尝试，可在排查后手动 `force`。

通过 arXiv 身份验证的新论文按以下流程筛选：

1. V4-Pro 非思考高召回初筛：输入标题、分类和摘要前 480 字；无法明确排除时继续复筛。
2. 对全部初筛保留的未完成项，用 V4-Pro 非思考模式核验完整摘要（最多 8,000 字符），按实际研究对象和具体机制区分主线、方法参考、明确无关与不确定。只在摘要完整且排除置信度至少 0.9 时淘汰；缺少摘要、截断或边界不确定的候选保留。每批最多 20 篇、输出最多 4,096 Token，只返回四个短字段。已完成的严格判断和旧完整摘要排除结果直接复用，新范围核验单独缓存。
3. V4-Pro Thinking `max` 严格复筛：输入完整公开摘要，判断是否符合直接相关或方法参考入口。入选项保留全部评分、摘要和证据校验；未入选项只输出 `id`、`selected=false`、`reason_code`，不再生成长篇摘要、标签、分项评分或引文。

```text
直接相关 = (VLA OR WAM) AND (泛化研究 OR 鲁棒性研究)
方法参考 = 机器人学习或序列控制 AND 具体可借鉴贡献
           AND (失败学习 OR 控制表征 OR 信用分配
                OR 数据效率/主动收集 OR 定向数据集/评测)
论文 Feed = (直接相关 OR 方法参考) AND 实质贡献
优先关注 = 表征学习，尤其是结合少数据或失败经验利用
```

泛化涵盖未见物体、任务、环境、语言组合、机器人本体、动力学与分布外迁移；鲁棒性涵盖观测/语言扰动、执行/接触误差、长程误差积累，以及失败检测、纠正和恢复。方法、分析、系统比较、直接针对该主线的基准/数据集均可。普通同分布成功率提升、加速压缩或背景中泛称“robust/generalizable”不自动入选。WAM 需将动作/控制与世界状态或未来观测建模结合，纯视频生成不自动算 WAM。

表征、少样本和失败数据是优先项，不要求同时具备。没有提出新表征的 VLA 泛化方法、没有失败数据的 WAM 鲁棒性研究仍可入选。方法参考也不要求已有 VLA/WAM 或分布外实验：模仿学习、扩散策略、离线 RL、控制表征、相关序列决策理论等，只要提供可具体支持课题的机制即可。通用 embedding、普通机械臂 benchmark、一般 RL/表征标签或泛泛的“sample-efficient”宣传不能独立入选。

当前研究兴趣可表述为：**有限数据下，利用失败与恢复经验学习任务相关的状态—动作—后果表征，提高 VLA/WAM 的泛化与鲁棒性**。失败轨迹中的正常转移仍可支持动力学学习，具体错误和恢复片段可提供价值/进度与纠正信号；不能将整条失败轨迹的每个动作都当成负样本。仅做失败检测，不等于已从失败中改进策略。

进一步检验：在相同示范与交互预算下，失败/恢复监督能否使表征对任务无关变化稳定、对关键状态与动作后果敏感，进而改善未见环境中的泛化和恢复。比较只更新策略与同时约束表征的效果，区分目标机器人数据、人类视频/仿真预训练、在线交互及人工标注成本。

初筛保持高召回，只有能排除两个入口时才拒绝；摘要片段不足以排除时交给完整摘要核验。复筛对入选项返回 VLA/WAM、方法借鉴、泛化、鲁棒性、表征、失败学习、数据效率相关性和方法新颖性、证据质量、可复现性；总体分数按贡献与证据综合排序，不平均所有维度。在匹配程度与证据相当时主线优先，不设配额凑数。分类为 `vla-generalization-robustness`、`wam-generalization-robustness`、`method-reference`；同时符合两个入口时优先归入主线。规则版本为 `2026-12-07-v7`，旧判断不会混入当前 Feed。

方法参考覆盖动作条件预测与可供性/不变表征、失败学习与时序信用分配、离线强化学习与纠正模仿、目标重标记、表征保持/读出、主动数据收集及定向数据集/评测。必须说明借鉴哪种已有机制、用于哪个学习或评测环节。入选项的 `transfer_note` 在页面、邮件、Markdown 和 RSS 显示为“可借鉴”，明确区分论文已报告结果与尚待验证的 VLA/WAM 迁移；普通数据集规模扩充或排行榜不能冒充定向评测。

下列文献已于 2026-12-07 核验官方论文页面，可用作研究起点；这是阅读清单，不会作为当天新论文写入 Feed：

| 文献 | 对当前设想的参考价值 |
| --- | --- |
| [AFIL / Failing Forward](https://arxiv.org/abs/2605.08434) | 利用在线产生的失败轨迹训练失败动作生成器，为 VLA 动作采样提供自适应负向引导；与失败数据利用直接相关。 |
| [AGRA / Making Foresight Actionable](https://arxiv.org/abs/2606.12217) | 对齐 WAM 中的视频特征与空间语义表征，研究动作解码器关注交互区域及对无关区域扰动的鲁棒性。 |
| [ARPS / The Right Future for Action](https://arxiv.org/abs/2609.23369) | 学习紧凑的动作相关预测状态，研究哪些未来信息有助于控制及分布偏移下的泛化。 |
| [Anchor-Align](https://arxiv.org/abs/2607.13429) | 通过表征锚定和语言—动作对齐缓解 VLA 微调后的表征漂移，并评测未见目标/布局。 |
| [Foresight](https://arxiv.org/abs/2606.23085) | 使用动作条件世界模型潜表征和任务级成败标签做长程失败检测；提供弱监督信号设计参考，不等同于策略改进。 |
| [ReRead](https://arxiv.org/abs/2611.20465) | 冻结机器人策略骨干，通过当前及历史缓存预测动作残差；提示要区分缺少有效表征与表征读出错误。 |
| [Do World Action Models Generalize Better than VLAs?](https://arxiv.org/abs/2603.22078) | 对比 VLA/WAM 在视觉与语言扰动下的表现，作为鲁棒性评测设计参考；结论受测试模型与训练设置限制。 |

经典与邻近领域可从 [DAgger](https://proceedings.mlr.press/v15/ross11a.html)、[Hindsight Experience Replay](https://proceedings.neurips.cc/paper/2017/hash/453fadbd8a1a3af50a9df4df899537b5-Abstract.html)、[Deep Bisimulation for Control](https://arxiv.org/abs/2006.10742) 和 [Fail2Progress](https://arxiv.org/abs/2509.01746) 入手，分别考察执行状态分布上的纠正、可重标记目标的失败经验复用、与任务无关变化的表征不变性、以及针对真实失败的数据生成。上述工作并非都属于 VLA/WAM，列在此处供方法借鉴。

每篇论文还必须满足：arXiv API 或已核验日期的官方新投稿列表返回的 ID 与 `arxiv.org/abs/{id}` 官方摘要页一致。页面直接显示 arXiv ID、摘要页、PDF 和可用的 DOI/代码链接。

网页和邮件使用“本期论文”，并显示明确的公告日期。缓存分别记录 `digest_date`、`news_date`、`paper_date` 和采集版本；旧滚动新闻窗口的成功记录不能充当新的昨日新闻快照。JSON 保留兼容键 `papers_today`，同时提供新闻/论文日期及包含上下界的窗口。费用始终按实际调用日计入，新闻 Prompt 和日常预算不变。历史补跑的 `--date` 仍指日报日期，并要求已保存的新闻快照与配置的日期策略一致；若论文已超出官方近期列表且没有保存的成功状态，任务明确失败，不伪造历史或发布空结果。

arXiv 官方确认的停发日期通过 `papers.deferred_announcement_dates` 配置，日期使用美东时间。已加入 [2026 年 9 月 7 日停发公告](https://arxiv-org.atlassian.net/servicedesk/customer/portal/1/group/1/create/1)：对应北京时间 9 月 8 日无公告，论文记录为 `announcement_status=not_scheduled`；9 月 9 日恢复公告的查询从美东 9 月 4 日 14:00 开始，覆盖节日期间积压的投稿。这些是公告日期；当前 D−2 策略在对应的两天后生成日报。后续停发日期应依据官方公告维护；正常公告日 API 为空且备用列表无法完整核验时，仍报错并等待重试。

同样已加入 [美东 2026 年 10 月 12 日停发通知](https://arxiv-org.atlassian.net/servicedesk/customer/portals)：对应北京时间 10 月 13 日无公告；10 月 14 日恢复公告时，查询覆盖美东 10 月 9 日 14:00 至 10 月 13 日 14:00 的完整积压区间。目标公告日停发时，日报仍可发布新闻；邮件和 Pages 均成功后才写入成功标记，后续备用触发才能安全跳过。

已补充[美东 2026 年 11 月 11 日停发公告](https://blog.arxiv.org/2026/11/06/announcement-change-veterans-day/)：北京时间 11 月 12 日无新公告，11 月 13 日 09:00 恢复批次覆盖美东 11 月 10 日 14:00 至 11 月 12 日 14:00 的两天投稿，避免漏掉节日期间积压论文。也已依据[官方日历](https://info.arxiv.org/help/availability.html#2026-holidays)登记 11 月 26 日停发；北京时间 11 月 30 日的恢复批次覆盖美东 11 月 25 日至 27 日的投稿区间。恢复日若官方数据仍未更新，日期与完整性检查仍会阻止发布旧数据。

默认 100 万 Token / 1 美元预算由新闻与论文共享，费用上限仍为每天 1 美元。若目标公告批次论文较多而预算不足，工作流会在发布与发信前失败，保留上一版 Pages，并按实际计费日期保存独立的预算停止标记；后续自动触发直接跳过，不再重复采集或调用模型。该标记不代表日报已发送，次日不会沿用。手动 `force` 可在调整预算后继续，但仍累计当天已有用量，并复用已完成的新闻与论文筛选。可通过 `DAILY_RADAR_LLM_DAILY_TOKEN_LIMIT` 和 `DAILY_RADAR_LLM_DAILY_COST_LIMIT_USD` 调整上限，页面会按阶段记录用量。

降低重复 Token 消耗：逐项检查并保存合法判断，证据超长、字段错误或漏项只重试对应候选；当前日缓存未命中时最后回退到最近一次数据库，使跨日新闻中输入和规则完全相同的条目复用判断。规则、来源内容或热度输入变化仍会重新筛选。保持同一 V4-Pro 模型、Thinking max 复筛及原文证据要求，v7 Prompt 未变，已有检查点不失效。日志打印论文初筛总量、复筛候选及已完成/待处理数量，便于先评估剩余工作再批准临时补跑预算。

摘要补读继续采用高召回语义规则，不增加关键词门槛。引文修复只返回 1–4 个原文片段编号，输出最多 1,024 Token，不允许改变已有判断；每段由程序保证不超过 20 词及 160 字符，未知编号、空证据或额外字段仍报错。这两类调用同样计入当天累计 Token 和费用，不能保证任何规模的候选批次都能在固定预算内完成。

DeepSeek 响应中断（包括 `IncompleteRead`）会进入有限重试；已完成的候选不重新筛选。每次请求发出前，账本先按保守输入估算和最大输出额度预留 Token 与费用；收到服务端用量后原位结算，不重复累计。若进程被强制中断，未结算预留也会随数据库缓存保留，避免把可能已计费的失败调用当成免费调用。采集作业最长 180 分钟，费用与 Token 上限不变。手动选择 `phase=inspect` 并勾选 `force` 可只读查看缓存中的累计用量和检查点；不会采集、调用模型、发信或发布。

### “真实性”的技术边界

当前版本能确认：

- Feed/API 本身是否成功访问。
- 条目是否具有合法且可访问的 HTTP(S) 原始链接。
- 最终跳转域名是否匹配配置的官方或媒体域名。
- 论文 arXiv ID 是否与官方记录一致。
- Feed/arXiv 是否提供可解析的原始发布时间；缺失、格式无效或异常未来时间不会进入当期结果。
- 同一新闻是否存在多个已验证来源。
- Hacker News / 掘金是否确实给出达到配置门槛的榜单排名或互动量。

这些检查保证来源与热度可追溯，并不能自动证明报道或社区帖子中的每个事实都正确。事实层真实性仍需要一手公告、多源交叉印证或人工复核；系统不会把单个社区帖子标记为“官方已证实”。

详细设计和下一阶段候选见 [`docs/ROADMAP.md`](docs/ROADMAP.md)。

## GitHub Pages 自动部署

自动部署包含在 [`.github/workflows/pages.yml`](.github/workflows/pages.yml)。仓库需要：

- Actions Secret `DEEPSEEK_API_KEY`：已设置；
- Repository variable `ARXIV_CONTACT_EMAIL`：只用于合规 User-Agent；
- Actions Secret `DAILY_RADAR_EMAIL_USERNAME`：163 邮箱地址；
- Actions Secret `DAILY_RADAR_EMAIL_AUTH_CODE`：163 客户端授权码，不是登录密码。

要解决 GitHub 定时可能延迟数小时的问题，还需部署 [`aliyun-fc/`](aliyun-fc/) 中的事件函数，并把仅限本仓库、具有 Actions 读写权限的 GitHub fine-grained token 保存为阿里云 FC 环境变量 `GITHUB_ACTIONS_TOKEN`。该 Token 不进入 GitHub 仓库；需要隐藏控制台明文时可进一步接入 KMS。

收件地址默认等于发件账号，不需要再设置第二个邮箱。自动日报把邮件发送视为完整成功的一部分：两个邮件 Secret 缺失或 SMTP 发送失败时不会写入当日成功标记，后续备用时间会继续重试，并保留上一版成功的 Pages。

完整的 Pages/邮件设置见 [`docs/GITHUB_PAGES.md`](docs/GITHUB_PAGES.md)，凌晨调度的阿里云设置见 [`docs/ALIYUN_FC_DISPATCHER.md`](docs/ALIYUN_FC_DISPATCHER.md)。

## 命令与 API

```text
daily-radar init
daily-radar seed-demo
daily-radar purge-demo
daily-radar collect --kind news|paper|all|publish
daily-radar verify --kind news|paper|all
daily-radar export  # 昨天新闻、前天公告论文；均按北京时间日历日期
daily-radar export --paper-period recent
daily-radar export --paper-period all
daily-radar build-site --output site
daily-radar send-email --site-url https://allthingsone.github.io/daily-ai-radar/
daily-radar restore-usage --url https://allthingsone.github.io/daily-ai-radar/data/latest.json
daily-radar validate-prompts
daily-radar status
daily-radar serve --host 127.0.0.1 --port 8000
```

HTTP API：

- `GET /health`
- `GET /api/items?kind=news&important=true&period=recent`
- `GET /api/items?kind=paper&important=true&period=today`
- `GET /api/runs`
- `GET /api/sources`
- `GET /api/llm-usage`
- `POST /api/items/{id}/feedback`，JSON 为 `{"value":"saved|read|not_relevant"}`

## 测试

```bash
PYTHONPYCACHEPREFIX=/tmp/daily-radar-pycache \
  python -m unittest discover -s tests -v
```

## 数据与合规

- arXiv 元数据只通过其公开 API 或官方当日新投稿列表获取，并校验 ID 与官方摘要页；定时部署前请在 `user_agent` 中换成真实联系邮箱。
- 项目默认保存论文摘要页和 PDF 链接，不重新托管论文 PDF。
- RSS 正文仅保存 Feed 已公开提供的摘要；社区采集只读取公开榜单、原帖元数据和互动计数，不绕过登录、付费墙或访问控制。
- API Key 不写入数据库、导出文件或日志。
- 邮箱地址和 SMTP 授权码不写入仓库或页面；Actions 日志不打印收件地址。
- DeepSeek 只接收来源公开提供的标题、摘要、发布日期和来源标签，不接收邮箱配置。
- `outputs/` 只导出通过来源验证或被发布站点限制自动访问的条目；无来源、域名不匹配和演示数据不导出。默认每日导出不会用往日论文填充当天结果。

## 项目结构

```text
config/                     来源、DeepSeek、预算与邮件主机配置
prompts/                    可直接修改和版本化的筛选 Prompt
src/daily_radar/
  collectors/              RSS/Atom 与 arXiv 采集器
  processing/              规范化、去重与新闻事件聚类
  web/                      FastAPI Dashboard
  llm.py                    DeepSeek 筛选、JSON 校验与预算控制
  mailer.py                 163 SMTP 日报
  static_site.py            GitHub Pages 静态站点生成器
  db.py                     SQLite 数据层
  pipeline.py               任务编排
  exporter.py               JSON/Markdown/RSS 导出
tests/                      离线单元测试
data/                       本地数据库（默认不提交）
outputs/                    导出结果（默认不提交）
site/                       本地 Pages 构建结果（默认不提交）
aliyun-fc/                 准时检查并触发 GitHub Actions 的阿里云事件函数
.github/workflows/pages.yml 每日采集与 GitHub Pages 发布
```

# 修改筛选 Prompt

五个文件分别控制共同事实边界、新闻筛选、论文高召回初筛、完整摘要范围核验和严格复筛：

- `system.md`
- `news_screening.md`
- `paper_triage.md`
- `paper_scope.md`
- `paper_screening.md`

修改流程：

1. 直接编辑对应 Markdown 文件。
2. 新闻、论文初筛和论文复筛 Prompt 必须保留 `{{schema_json}}` 与 `{{candidates_json}}`。
3. 不要删除 Prompt 要求的 JSON 字段；这些字段会由 `llm.py` 严格校验。
4. 在 `config/settings.yaml` 中递增 `prompt_version`，并同步 `src/daily_radar/config.py` 的默认值；演示数据自动使用该默认版本。当前版本为 `2026-12-07-v7`（VLA/WAM 泛化与鲁棒性 + 方法参考）。
5. 运行以下离线检查，不会调用 DeepSeek：

```bash
daily-radar validate-prompts
python -m unittest discover -s tests -v
```

6. 推送后先在 GitHub Actions 手动执行一次工作流，观察筛选结果和 Token 用量，再等待下一次定时运行。

论文初筛和严格复筛会分别保存自己的 Prompt SHA-256；每条正式结果都会保存当前 `prompt_version`。页面、导出和邮件只读取当前版本的结果，因此修改规则后不会把旧 Prompt 的判断混入当前 Feed。采集成功记录也保存版本，`publish` 只复用当天且版本相同的结果，避免新规则被同日旧结果跳过；未记录版本的旧缓存会重新筛选。若当天已完整发布，手动工作流仍需勾选 `force` 才能越过当日发送去重，且会重新消耗预算并发送邮件。

论文有两个入口，共同要求实质贡献：直接相关为 `(VLA OR WAM) AND (泛化研究 OR 鲁棒性研究)`；方法参考为 `机器人学习/序列控制 AND 具体可借鉴贡献 AND (失败学习 OR 控制表征 OR 信用分配 OR 数据效率/主动收集 OR 定向数据集/评测)`。方法参考无需已有 VLA/WAM 或泛化实验，但必须提供具体的 `transfer_note`，说明借鉴哪个机制，并区分已报告结果与尚待验证的迁移。表征、少数据、失败经验不要求同时具备；通用 embedding 发布和普通机械臂 benchmark 不作为独立入口。方法参考通过分类标签与“可借鉴”说明显示在页面、邮件及导出中。

调整范围时必须同步检查 `paper_triage.md`、`paper_scope.md` 与 `paper_screening.md`，避免前置阶段先淘汰新方向；增加布尔字段、分类或维度时，也必须同步 `paper_policy.py` 的共享定义、`llm.py` 的分类门槛与测试。新闻 Prompt 不受此次论文方向调整影响。版本字段目前由新闻与论文共用，因此同日切换版本后会重新核验新闻，不能直接沿用旧版本成功状态；费用仍计入原有当天额度。

当前节费优化不改变 v7 的两个入选入口。完整摘要范围核验使用独立 Prompt 和缓存，只输出 `id/candidate/route/confidence`；明确排除要求完整摘要和至少 0.9 置信度，其他候选继续严格复筛。`llm.py` 在严格请求中附加 `compact-rejection-v1` 输出约定：未入选项仅返回 `id/selected/reason_code`，入选项仍返回原有完整结构并通过严格校验。v7 规范 Prompt 和已有检查点保留，避免为已完成判断重复付费。

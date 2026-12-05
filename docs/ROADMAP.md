# 路线图

最后更新：2026-12-05。这份文件取代竞赛期的 `docs/development/MASTER_PLAN.md` 作为**前进方向**的
唯一来源；MASTER_PLAN 保留为历史记录（它描述的是 2026 年 9–10 月的参赛排期）。

排序原则：**先让"可验证"名副其实，再让人用得起来，最后才是加能力。** 每完成一项，把状态从
`☐` 改成 `[x]` 并写明验收证据。

## 已完成

- [x] 四权分离主链（Provider → 确定性计算 → Evidence Ledger → Validator）
- [x] 离线测试全绿：1879 passed / 0 failed（2026-12-05）
- [x] CI 三作业全绿（3.11 / 3.12 / 容器）
- [x] 第一份**真实模型**四变体消融（`docs/development/REAL_ABLATION_20261205.md`）
- [x] 快照缺失用例改为显式跳过，clone 后测试套件不再变红

## P1 可信度（进行中）

- [x] 真实消融落盘并记录两次运行的差异
- [ ] **数据新鲜度**：股票池刷到最近交易日
  验收：`build_cn_universe.py` 以新截止日重建 ≥30 只，`audit_cn_snapshots.py` 无 `blocked`，
  `research_peer_valuation` 在 3 个行业各取一只均 `peer_count >= 3`。
  *目前只有 5 只食品饮料 @2026-12-04。*
- [ ] **Real 层基准**（CARD-11 的 Real/Holdout 目前恒 `TARGET / TO BE MEASURED`）
  验收：`scripts/fetch_benchmark_real.py` 采集到可授权的真实材料并产出读数；不能采集就明确写"未采集"。

## P2 可用性

- [x] README 改为产品/开源口径，状态与边界如实标注
- [x] 贡献指南与路线图
- [x] **从零按 README 跑通**（2026-12-05）：干净目录、只用 README 里写过的命令，实测 7 分钟
      （依赖安装 6 分钟），修掉三处文档问题，记录见 [FIRST_RUN_20261205.md](development/FIRST_RUN_20261205.md)。
      *未验证：真实 GitHub clone（本机网络拦截）；未做：找第三方真人实测。*
- [ ] 工作台 4 个缺页：CARD-02 对照 / CARD-08 估值 / CARD-10 备忘录 / CARD-13 并列展示
  验收：`workbench/demo/` 新增页 + `smoke_workbench.py` 全绿（不得改动 `workbench.py` 既有页面）。
- [ ] 文档级 run 的 `valuation.xlsx` 缺口：补 symbol 级行情证据，或在 UI 明说"文档级 run 不做估值"

## P3 工程质量

- [ ] `workbench.py` 拆分（283KB 单体，页面函数已被测试当契约锁住）
- [ ] Python 版本统一（文档写 3.11、CI 跑 3.11/3.12、本机测试环境 3.12）
- [ ] 让 26 条需要真实快照的用例也能在 clone 上跑（license-safe 的确定性夹具，替代 skip）
- [ ] 任务队列 SQLite 化（当前本地 JSON + 线程池，适合单机 Demo）

## P4 能力（需要先决策）

- [ ] **DCF**：`AGENTS.md` 明确禁止重新引入已移除的 DCF 流水线，而 CARD-16 把它列为决赛卡。
  两者冲突，未决策前不动。
- [ ] 质量诊断（CARD-17）、Bull/Bear（CARD-19）、产业链（CARD-21）：按实际使用需求再评估。

## 不做什么

- 不接券商账户、不做交易执行、不提供个性化投资建议；
- 不为了"多 Agent / MCP / Skill"等技术名词过度工程化；
- 不把 dry-run / mock 读数当作模型能力；
- 不在没有证据时补数字、补参考价、补汇率。

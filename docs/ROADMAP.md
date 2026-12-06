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

- [x] 真实消融落盘并记录两次运行的差异；**2026-12-06 用例集 7 → 16**（银行/消费组合、畸形代码、价格窗口、报告生成、价格越界、早截止财务、中文名解析、同业缺字段），
      真实重跑结果见 `docs/development/REAL_ABLATION_20261206.md`
- [x] **数据新鲜度**（2026-12-05）：128 只股票池整池刷到 `2026-12-04`，7.4 分钟、0 失败；
      同行估值 128/128 可用、审计 `blocked = 0`。记录见 [SNAPSHOT_REFRESH_20261205.md](development/SNAPSHOT_REFRESH_20261205.md)。
- [ ] **旧夹具里的未来披露**：7 份 `@20260810/@20260813` 快照存着 `available_at` 晚于截止日的
      2026H1 三张表。运行时被 provider 过滤，不构成未来函数，但文件本身不干净。
      验收：重建这 7 份夹具后审计不再报 `future_statements_present`，且相关测试读数不变。
- [~] **CI 偶发失败**：annotations 首次定位到具体用例 ——
      `tests/test_agent_research_api.py::test_agent_research_response_hides_secrets_and_paths`
      报 `JSONDecodeError`（拿到的是空 body）。已做两件事：
      ① API 增加兜底异常处理，任何未预期异常也返回统一信封（500 + `INTERNAL_ERROR`，不回显内部细节），
      500 路径不再出现空 body；② 该用例先断言状态码与 body 再解析 JSON，失败时能直接看到实际响应。
      待观察：下一次 CI 是否还红；若仍红，annotations 会带上断言里的实际响应文本。
      本机压测（2026-12-05）：单用例连跑 15 次、整个 `test_agent_research_api.py` 连跑 10 次，
      **25 次全绿**，说明这个偶发不在本地代码路径上，更像 CI runner 的一次性抖动。
      随后一次 CI 又红，但这次是同一文件里的另一个用例
      （`test_agent_research_create_query_and_trace_flow`），同样 JSONDecodeError；
      已把该用例的三处请求也改成"先断言状态码与响应体"，下次失败会带上实际 body。
      3.14 仍暂不进矩阵（本机 3.14.7 全量通过）。
- [ ] **Real 层基准**（CARD-11 的 Real/Holdout 目前恒 `TARGET / TO BE MEASURED`）
  验收：`scripts/fetch_benchmark_real.py` 采集到可授权的真实材料并产出读数；不能采集就明确写"未采集"。

## P2 可用性

- [x] README 改为产品/开源口径，状态与边界如实标注
- [x] 贡献指南与路线图
- [x] **从零按 README 跑通**（2026-12-05）：干净目录、只用 README 里写过的命令，实测 7 分钟
      （依赖安装 6 分钟），修掉三处文档问题，记录见 [FIRST_RUN_20261205.md](development/FIRST_RUN_20261205.md)。
      *未验证：真实 GitHub clone（本机网络拦截）；未做：找第三方真人实测。*
- [x] **工作台 CARD-08 相对估值页**（2026-12-05）：`workbench/demo/valuation.py` + 
      `demo_service.valuation_view`，展示目标倍数、同行分布区间（p25/中位/p75）、公式与证据
      id、Validator 闸门（缺股本时隐含价被清空）、逐家纳排理由；冒烟 27/27。
- [x] **CARD-08 三情景与敏感性接线**（2026-12-05）：`demo_service._scenario_block` 用
      `research_summary` 的关键指标 + 同行目标倍数喂 `valuation.build_valuation`，得到
      Bear/Base/Bull × PE/PB/PS 九宫格与 PE×EPS、PB×BPS 两张矩阵；缺输入则不出数并写明缺什么。
- [x] **工作台 CARD-10 投资备忘录页**（2026-12-05）：`workbench/demo/memo.py` +
      `demo_service.memo_view`，十一节 + 句级三态标注 + 证据附录 + 结论回图谱；缺输入的
      「估值 / 催化剂」两节如实 `data_unavailable`，不补句子；冒烟 25/25。
- [x] **工作台 CARD-13 来源冲突页**（2026-12-05）：`workbench/demo/conflict.py` +
      `demo_service.conflict_view`，用已提交的真实夹具对（annual_05 + announcement_04）并列
      展示 900,000 → 1,000,000 的裁决、规则 id 与「旧值留痕」判据；冒烟 26/26。
- [x] **工作台 CARD-02 财务规范化页**（2026-12-05）：`workbench/demo/normalization.py` +
      `demo_service.normalization_view`，原始披露值 → 规范值（元/期间/口径/版本/页码）+ 6 条
      投影映射（`net_profit` 的两套口径分开）+ 规范化告警；冒烟 27/27。
      **工作台 4 个缺页至此全部补齐。**
  验收：`workbench/demo/` 新增页 + `smoke_workbench.py` 全绿（不得改动 `workbench.py` 既有页面）。
- [ ] 文档级 run 的 `valuation.xlsx` 缺口：补 symbol 级行情证据，或在 UI 明说"文档级 run 不做估值"

## P3 工程质量

- [~] `workbench.py` 拆分（原 262KB / 5189 行）：已抽出三层 —— **视觉层**
      （`APPLE_TOKENS` + `_plotly_template` + `style()`，1478 行）、**数据层**（`load_research` +
      11 个 `cached_*`，68 行）、**页面外框层**（页头 / 研究路径条 / 跨模块入口，约 140 行），
      入口降到 3939 行；进而把「每日复盘」整页（371 行）迁入 `workbench/pages/daily_review.py`，
      两个共用渲染助手移入 `workbench/ui.py`；随后把 14 个纯格式化助手（`cn_money`、
      `evidence_id`、标签与小组件）移入 `workbench/present.py`，入口降到 3350 行；
      守卫 10 条，冒烟 27/27。再迁出 trace 与 evidence 两页（`_trace_view` 移入数据层，
      供 overview 复用），入口降到 3098 行。随后把 overview 依赖的共用助手归位（格式化类进
      present、交互片段进 ui、报告发现进 data），再把 overview 本身（433 行）迁出，
      入口降到 2576 行。再迁 market 与 financials 两页（含 `_render_missing_financial_notice`），
      入口降到 2395 行。再迁 financial_analysis（连同 6 个 _analysis_* 助手与 2 张标签表），
      入口降到 2115 行。再迁 evaluations / tasks / report（`_currency_of` 进 present、
      `_report_toc_html` 进 present、`_latest_validated_agent_report` 进 data），入口降到 1777 行。
      再迁 valuation_safe、documents 与 agent_research 整簇（540 行，含账户条与会话轮询；
      `_railcard_html` / `_seconds_between` 进 present），入口降到 900 行。
      再迁 landing（Hero / Problem / Workflow / FeatureCards / CaseStudy / Architecture /
      demo_cases / open_demo_case，含 DEMO_CASES 常量），入口降到 748 行。
      **拆分收工：5189 → 748 行（-86%）**，入口只剩导航、`main()` 与 import。
- [x] **信任关键模块的覆盖率补强**（2026-12-05）：三个校验器按失败分支补用例——
      `valuation_validator` 73% → **100%**、`conflict_validator` 78% → **100%**、
      `acme_validator` 81% → **100%**（合计新增约 45 条用例）。过程中修掉一个真问题：
      敏感性矩阵含非数值格子时校验器会抛异常（等于替调用方做了通过判定），
      现在返回 `sensitivity_values_not_numeric`。`finfuzz_validator` 也已到 100%（16 条：
      报告形状、行/结果一一对应、阶段归因、等价样本账、总体可复算、逐错误类型行、spec 形状）。
      `fragility_validator` 也到 100%（16 条：割集真伪/最小性/完整性、阈值白名单与来源解析、
      距离可复算与 at_threshold/violated 自洽、单点一致性、节点解析、状态一致性、输入透明性）。
      **七个校验器（valuation / conflict / acme / finfuzz / fragility / graph / temporal）均 100%。**
      temporal 那轮又抓到一个真问题：缺 node_id 的 state_diff 条目被 str(None) 变成名为 None 的节点，
      既不报「缺 id」，还会污染超集判断；现在改为取空串并跳过。
      graph 那轮补了：孤立事实、数字无绑定（登记表复算失败也算无绑定）、证据以计算形式发布、
      推论无推导/观点无假设、悬空 claim 与 calculation、计算不可复算/无值/值不符、
      追溯不到页码、依赖环（注入式构造）、thesis 状态过期、pending 警告、corpus 聚合。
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

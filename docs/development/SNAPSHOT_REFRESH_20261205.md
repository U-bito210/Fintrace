# 股票池刷新到 2026-12-04（2026-12-05）

目的：把「真实数据可用」从口号变成可核验的事实。此前 128 只快照全部停在 2026-09-23，只有
5 只食品饮料被单独刷到 12 月。

## 命令与耗时

~~~powershell
python scripts/build_cn_universe.py --start-date 20261101 --end-date 20261204 `
  --research-as-of 2026-12-04T23:00:00+08:00 --continue-on-error
~~~

`{"built_count": 123, "skipped_count": 5, "failed_count": 0}`，**7.4 分钟**，约 768 次 Tushare 调用。

## 结果

| 指标 | 数值 |
|---|---|
| `@20261204` 快照 | **128 / 128**（23 个申万一级行业） |
| 同行估值可用 | **128 / 128**，`peer_count >= 1`，**0 异常** |
| 抽查三行业 | 000568.SZ 同行 10、000333.SZ 同行 4、000538.SZ 同行 6，`validation.valid = true` |
| 快照审计 `blocked` | **0**（273 份快照：6 pass / 267 warning） |

## 审计里的 warning 是什么

267 份快照都带 `missing_statement_values`，它是「有字段为空」的提示，不区分必需与可选。按
`counts` 拆开看，新增的 128 份里：

- **可选字段**缺失 7387 处：`ebitda` 5360、`free_cash_flow` 1063、`ebit` 964 —— 这些本来就是
  可选指标，缺了不影响估值；
- **必需字段**缺失 59 处，集中在 10 只：`total_shares` 47、`net_profit` 9、`operating_cash_flow` 1。
  但 128 只的同行估值全部可用——说明这些缺口落在早于估值窗口的期间上，没有进入计算。

## 顺带查出的一个旧问题（不是本次刷新产生的）

审计报告里 `future_statements_present` 只出现在 **7 份旧快照**（`*_20260810_*`、`*_20260813_*`）：
它们的 `research_as_of` 是 2026-08-10/13，却存着 `available_at = 2026-08-15` 的 2026H1 三张表，
即**文件里含有研究时点之后的披露**。运行时是安全的——`SnapshotProvider.financial_statements`
会按 `available_at <= cutoff` 过滤（`src/cn/providers/snapshot.py:74-78`），所以这不是运行时
未来函数；但「快照文件本身不干净」仍是一个隐患：任何绕开 provider 直接读 JSON 的路径都会看到
未来数据。已记入路线图作为后续清理项。

## 未做

- 没有重建历史 `@20260923` 快照（它们仍是测试依赖的固定夹具，且构建脚本按截止日跳过已存在文件）；
- 没有把刷新做成定时任务（当前是手动脚本）。
